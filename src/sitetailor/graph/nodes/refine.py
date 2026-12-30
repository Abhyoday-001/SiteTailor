"""Refinement loop: champion / challenger, one issue per round (docs/architecture.md -> "Refinement loop")."""
import json
import re
from pathlib import Path

from sitetailor.graph.nodes.audit import audit as run_audit
from sitetailor.graph.nodes.code_builder import EditError, restore
from sitetailor.graph.nodes.visual_diff import sections_for
from sitetailor.schemas.claims import PLAIN_STEMS, WORD, stem, unsupported


def save(run_dir: Path, report, rounds: list[dict]) -> Path:
    path = Path(run_dir) / "audit.json"
    path.write_text(json.dumps({"report": report.model_dump(), "rounds": rounds}, indent=2), encoding="utf-8")
    return path


def key(finding: str) -> str:
    """Stable identity of a finding: line numbers and axe targets/viewport move when files change."""
    s = re.sub(r":\d+\b", "", finding)
    return re.sub(r" \(\w+, [\w-]*(desktop|mobile)\)| at .*$", "", s)


def locate(issue: str, page: dict) -> str:
    """Pin a critic issue to the section whose visible text it quotes, named as axe names sections,
    so the supervisor can route it (the critic sees only screenshots, never ids or files)."""
    quotes = [q.lower() for q in re.findall(r"['\"‘“]([^'\"’”]{4,})['\"’”]", issue)]
    for s in page.get("sections", {}).get("desktop", []):
        text = s["text"].lower()
        if any(q in text for q in quotes):
            i, tag = s["key"].split(":", 1)
            where = f"#{tag.split('#', 1)[1]}" if "#" in tag else "footer" if tag == "footer" else \
                "the hero (first section)" if i == "0" else None
            return f"{issue} (in section {where})" if where else issue
    return issue


def new_words(page: dict, new_page: dict) -> list[str]:
    """Words an automatic fix brought to the approved text that could be a claim (schemas/claims.py)."""
    def text(p):
        return " ".join(s["text"] for view in p.get("sections", {}).values() for s in view)
    return unsupported(text(new_page), PLAIN_STEMS | {stem(w) for w in WORD.findall(text(page))})


def same_pixels(a: dict[str, str], b: dict[str, str]) -> bool:
    """Every viewport's screenshot is byte-identical (False when there are none to compare)."""
    return bool(a) and a.keys() == b.keys() and all(Path(a[v]).read_bytes() == Path(b[v]).read_bytes() for v in a)


def refine(site_dir: Path, run_dir: Path, *, patch, build, critic=None, cfg: dict | None = None, audit=run_audit):
    """patch(issue, failed_fixes) -> (old_texts, paths); critic = (top_issue(shots, ignore), judge(issue, a, b)).
    The champion is the site as it stands; a losing challenger is restored byte for byte and rebuilt."""
    cfg = {"max_rounds": 6, "stop_after_losses": 2, **(cfg or {})}
    gates = cfg.get("gates")
    site_dir, run_dir = Path(site_dir), Path(run_dir)
    report, page = audit(site_dir, run_dir / "audit" / "round-0", gates=gates)
    log, failed, losses = [], {}, 0
    for n in range(1, cfg["max_rounds"] + 1):
        issues, kind = report.issues(), "deterministic"
        if not issues and critic:
            design = critic[0](report.screenshots, [i for i, f in failed.items() if f])
            issues, kind = ([locate(design, page)] if design else []), "design"
        if not issues:
            break
        issue = issues[0]
        entry = {"round": n, "kind": kind, "issue": issue}
        try:
            old, paths = patch(issue, failed.get(issue, []))
        except (EditError, ValueError) as e:
            entry.update(result="no patch", reason=str(e)[:300])
        else:
            ok, build_log = build(site_dir)
            new, new_page = audit(site_dir, run_dir / "audit" / f"round-{n}", build_ok=ok, build_log=build_log, gates=gates,
                                  champion_sections=page["sections"], allowed=sections_for(site_dir, paths))
            before = {key(i) for i in report.issues()}
            after = {key(i) for i in new.issues()}
            reasons = [] if ok else ["build failed"]
            reasons += [f"new problem: {i}" for i in new.issues() if key(i) not in before]
            if added := new_words(page, new_page):
                reasons.append(f"adds words the approved text does not have: {', '.join(added[:8])}")
            reasons += [f"visual diff: {f}" for f in new.visual_diff.findings]
            if kind == "deterministic" and key(issue) in after:
                reasons.append("issue still present")
            if kind == "design" and not reasons and same_pixels(report.screenshots, new.screenshots):
                reasons.append("no visible change")  # nothing to judge; saves loading the critic
            if kind == "design" and not reasons and not critic[1](issue, report.screenshots, new.screenshots):
                reasons.append("critic: not better, or worse elsewhere")
            entry.update(paths=paths, result="won" if not reasons else "lost", reason="; ".join(reasons)[:500])
            if not reasons:
                report, page, losses = new, new_page, 0
                log.append(entry)
                continue
            restore(site_dir, old)
            build(site_dir)  # dist back to the champion
        failed.setdefault(issue, []).append(entry.get("reason", ""))
        losses += 1
        log.append(entry)
        if losses >= cfg["stop_after_losses"]:
            break
    return report, log
