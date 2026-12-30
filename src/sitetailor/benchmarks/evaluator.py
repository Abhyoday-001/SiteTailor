"""Batch benchmark (docs/benchmark-protocol.md): pipeline vs a single-prompt baseline on the same model.

Pipeline arm = design -> assemble -> build -> audit -> refinement loop (deterministic fixes; the critic is off
unless --critic, to keep a batch short). The design is accepted without the human gate: this is a measurement
harness, not a client run. Baseline arm = one prompt to the same model for a single-file site, same audits.

    python -m sitetailor.benchmarks.evaluator --limit 8
"""
import argparse
import json
import re
import shutil
import time
from pathlib import Path
from statistics import mean

from sitetailor.schemas.brand_brief import BrandBrief

BRIEFS = Path(__file__).with_name("briefs_sample.jsonl")
OUT = Path("workspaces/benchmark")

BASELINE_SYSTEM = "You are a web developer. Answer with one complete HTML document and nothing else."
BASELINE_PROMPT = """Write a complete one-page website for this small business as a single index.html file
(inline CSS, no external JavaScript, Google Fonts allowed). Make it look professional and specific to the business.
Use only facts from the brief; never invent phone numbers, addresses, prices, hours or reviews.

Business brief:
{brief}"""


def scores(report) -> dict:
    """Lighthouse scores from the seo_a11y gate notes (absent if Lighthouse could not run)."""
    out = {}
    for n in report.seo_a11y.notes:
        if m := re.match(r"lighthouse performance (\d+)", n):
            out["performance"] = int(m.group(1))
        if m := re.match(r"lighthouse seo (\d+) accessibility (\d+)", n):
            out["seo"], out["accessibility"] = int(m.group(1)), int(m.group(2))
    return out


def summary(report) -> dict:
    return {"passed": report.passed, "build": report.build.passed, "issues": len(report.issues()),
            "security_findings": len(report.security.findings), **scores(report)}


def run_pipeline(brief: BrandBrief, run_dir: Path, vram, refine_fn, critic: bool) -> dict:
    from sitetailor.graph.nodes.assembler import assemble, build_site
    from sitetailor.graph.nodes.audit import audit
    from sitetailor.graph.nodes.design_director import propose
    from sitetailor.graph.nodes.refine import save

    t0 = time.perf_counter()
    with vram.stage("design", "design") as generate:
        spec = propose(generate, brief)
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "design.json").write_text(spec.model_dump_json(indent=1), encoding="utf-8")
    site = assemble(brief, spec, run_dir / "site")
    ok, _ = build_site(site)
    first = {}

    def recording_audit(*a, **kw):  # the loop's round-0 audit = first pass, before any fix
        report, page = audit(*a, **kw)
        first.setdefault("report", report)
        return report, page

    report, rounds = refine_fn(site, run_dir, audit=recording_audit, use_critic=critic)
    save(run_dir, report, rounds)
    return {"first_pass": summary(first["report"]), "final": summary(report), "rounds": len(rounds),
            "won": sum(r["result"] == "won" for r in rounds), "effects": [e.name for e in spec.effects],
            "build_ok_first": ok, "seconds": round(time.perf_counter() - t0, 1)}


def run_baseline(brief: BrandBrief, run_dir: Path, vram) -> dict:
    from sitetailor.graph.nodes.audit import audit

    t0 = time.perf_counter()
    facts = brief.model_dump_json(indent=1, exclude={"logo_path", "media_paths", "error_dsn", "languages"}, exclude_none=True)
    with vram.stage("baseline", "design") as generate:
        raw = generate(BASELINE_PROMPT.format(brief=facts), system=BASELINE_SYSTEM)
    m = re.search(r"<!doctype html.*?</html>|<html.*?</html>", raw, re.IGNORECASE | re.DOTALL)
    site = run_dir / "baseline"
    (site / "dist").mkdir(parents=True, exist_ok=True)
    (site / "src").mkdir(exist_ok=True)
    (site / "src/site.json").write_text('{"fonts": []}', encoding="utf-8")
    (site / "dist/index.html").write_text(m.group(0) if m else raw, encoding="utf-8")
    report, _ = audit(site, run_dir / "baseline-audit", build_ok=bool(m), build_log="no HTML document in the answer",
                      gates={"npm_audit": False})
    return {"final": summary(report), "seconds": round(time.perf_counter() - t0, 1)}


def run_live(url: str, run_dir: Path) -> dict:
    """The business's current site in the baseline's place: captured and measured, never built or changed."""
    from sitetailor.benchmarks.live import capture

    return {"live_url": url, "measured": capture(url, run_dir / "baseline-audit")}


def table(results: list[dict]) -> str:
    def rate(rows, key):
        return f"{sum(r[key]['passed'] for r in rows)}/{len(rows)}"

    def avg(rows, arm, k):
        vals = [r[arm][k] for r in rows if k in r[arm]]
        return f"{mean(vals):.0f}" if vals else "-"

    p = [r["pipeline"] for r in results if "pipeline" in r and "error" not in r["pipeline"]]
    b = [r["baseline"] for r in results if "final" in r.get("baseline", {})]
    lines = ["| | Pipeline (first pass) | Pipeline (after fixes) | Single-prompt baseline |", "|---|---|---|---|",
             f"| All gates pass | {rate(p, 'first_pass')} | {rate(p, 'final')} | {rate(b, 'final')} |"]
    for k in ("accessibility", "seo", "performance"):
        lines.append(f"| Lighthouse {k} (mean) | {avg(p, 'first_pass', k)} | {avg(p, 'final', k)} | {avg(b, 'final', k)} |")
    lines.append(f"| Open issues (mean) | {mean(x['first_pass']['issues'] for x in p) if p else 0:.1f} | "
                 f"{mean(x['final']['issues'] for x in p) if p else 0:.1f} | {mean(x['final']['issues'] for x in b) if b else 0:.1f} |")
    lines.append(f"| Time per site (mean s) | | {mean(x['seconds'] for x in p) if p else 0:.0f} | "
                 f"{mean(x['seconds'] for x in b) if b else 0:.0f} |")
    errors = [r["id"] for r in results if any("error" in r.get(a, {}) for a in ("pipeline", "baseline"))]
    lines.append(f"\n{len(results)} briefs; crashed runs: {', '.join(errors) or 'none'}.")
    return "\n".join(lines)


def main():
    from sitetailor import cli

    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=25)
    ap.add_argument("--critic", action="store_true", help="also run design rounds with the critic (slow)")
    ap.add_argument("--name", help="separate pipeline-only run in workspaces/benchmark-<name> (reuses the baseline arm)")
    ap.add_argument("--live", action="store_true", help="real businesses against their current sites (benchmarks/live.py)")
    ap.add_argument("--answers", action="store_true", help="add what an owner would answer at intake (made up, answers_sample.jsonl) to both arms")
    ap.add_argument("--only", nargs="+", metavar="ID", help="only these businesses")
    ap.add_argument("--reuse", metavar="NAME", help="with --answers or --live: take the other side from workspaces/benchmark-<NAME>; same facts, half the time, no new visits")
    ap.add_argument("--model", default="config/models.yaml", metavar="NAME", help="an Ollama model for every role, instead of the settings file")
    a = ap.parse_args()
    name = a.name or ("real" if a.live else "answers" if a.answers else None) or ("critic" if a.critic else None)
    if name and not re.fullmatch(r"[\w-]+", name):
        ap.error("--name: letters, digits, _ and - only")
    out = OUT.with_name(f"{OUT.name}-{name}") if name else OUT  # own results; the baseline arm is unchanged
    out.mkdir(parents=True, exist_ok=True)
    results_path = out / "results.jsonl"
    briefs = [json.loads(line) for line in (BRIEFS.with_name("briefs_real.jsonl") if a.live else BRIEFS).read_text(encoding="utf-8").splitlines() if line.strip()][:a.limit]
    if a.answers and not a.live:
        answers = {d.pop("id"): d for d in map(json.loads, BRIEFS.with_name("answers_sample.jsonl").read_text(encoding="utf-8").splitlines())}
        briefs = [{**b, **answers[b["id"]]} for b in briefs]
    briefs = [b for b in briefs if not a.only or b["id"] in a.only]
    results = [json.loads(x) for x in results_path.read_text(encoding="utf-8").splitlines()] if results_path.exists() else []
    old = OUT.with_name(f"{OUT.name}-{a.reuse}") if a.reuse else None
    ready = {r["id"]: r["baseline"] for r in map(json.loads, (old / "results.jsonl").read_text(encoding="utf-8").splitlines())} if old else {}
    done = {r["id"] for r in results}  # resumable: a rerun only does the briefs not measured yet
    for d in briefs:
        bid, live_url = d.pop("id"), d.pop("live_url", None)
        if bid in done:
            continue
        brief, run_dir, row = BrandBrief(**d), out / bid, {"id": bid}
        vram, _, _, refine_fn, _ = cli._stages(run_dir, a.model)
        arms = [("pipeline", run_pipeline, (brief, run_dir, vram, refine_fn, a.critic))]
        if bid in ready:
            row["baseline"] = ready[bid]
            for part in ("baseline", "baseline-audit"):
                if (old / bid / part).exists():  # a live site has only its audit
                    shutil.copytree(old / bid / part, run_dir / part, dirs_exist_ok=True)
        elif live_url:
            arms.append(("baseline", run_live, (live_url, run_dir)))
        elif not name or a.answers:  # other facts, so the old baseline would not be a fair other side
            arms.append(("baseline", run_baseline, (brief, run_dir, vram)))
        for arm, fn, args in arms:
            try:
                row[arm] = fn(*args)
            except Exception as e:  # noqa: BLE001 (one broken brief must not stop the batch; it is reported)
                row[arm] = {"error": f"{type(e).__name__}: {e}"[:300]}
        row["stages"] = [{"stage": s.stage, "seconds": s.seconds, "peak_vram_mb": s.peak_vram_mb} for s in vram.stats]
        results.append(row)
        with open(results_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        print(bid, json.dumps({k: v for k, v in row.items() if k != "stages"}), flush=True)
    (out / "summary.md").write_text(table(results) + "\n", encoding="utf-8")
    print(table(results))


if __name__ == "__main__":
    main()
