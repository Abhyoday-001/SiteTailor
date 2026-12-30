"""Run every gate on a built site once and return the AuditReport (+ the raw browser report for the visual diff)."""
import json
from pathlib import Path
from time import perf_counter

from sitetailor.graph.nodes import security_audit, seo_a11y_audit, visual_diff
from sitetailor.schemas.audit_report import AuditReport, GateResult
from sitetailor.tools import browser, scanners


def audit(site_dir: Path, out_dir: Path, *, build_ok: bool = True, build_log: str = "", gates: dict | None = None,
          champion_sections: dict | None = None, allowed: set[int] | None = None) -> tuple[AuditReport, dict]:
    """gates = config/pipeline.yaml `gates`. champion_sections: compare against them (refinement rounds)."""
    g = {"a11y": True, "seo": True, "security": True, "npm_audit": True, "visual_diff": True, "lighthouse_min_score": 90,
         **(gates or {})}
    site_dir, start = Path(site_dir), perf_counter()
    build = GateResult(name="build", passed=build_ok, findings=[] if build_ok else [build_log[-1500:]])
    if not build_ok:  # nothing to load
        skip = ["build failed"]
        empty = {n: GateResult(name=n, passed=False, skipped=skip) for n in ("security", "seo_a11y", "visual_diff")}
        return AuditReport(build=build, **empty), {}
    site = json.loads((site_dir / "src/site.json").read_text(encoding="utf-8"))
    # a page in another script must load that script's fonts; the brand font may have nothing to draw there
    main, *others = site.get("languages") or [{}]
    fonts = main.get("fonts") or site.get("fonts", [])
    pages = {x["href"].strip("/") + "/": x["fonts"] or site.get("fonts", []) for x in others}
    # every project page in the main language, one in each other language: they are the same template
    for x in [main, *others]:
        up = "" if x is main else x["href"].strip("/") + "/"
        found = sorted((site_dir / "dist" / up / "projects").glob("*/index.html"))
        pages |= {f"{up}{k}/": x.get("fonts") or site.get("fonts", []) for k in ("menu", "catalogue", "prices", "all-work") if (site_dir / "dist" / up / k / "index.html").exists()}
        pages |= {f"{up}projects/{f.parent.name}/": x.get("fonts") or site.get("fonts", []) for f in (found if x is main else found[:1])}
    page = browser.inspect(site_dir / "dist", out_dir, fonts=fonts, pages=pages, on_page=scanners.axe if g["a11y"] else None)
    lh = None
    if g["seo"]:
        speed = list({p.split("projects/")[0] + "projects" * ("projects/" in p): p for p in pages}.values())  # one project page per language
        with browser.serve(site_dir / "dist") as url:
            lh = scanners.worst([(p, scanners.lighthouse(url + p)) for p in ("", *speed)])
    seo = seo_a11y_audit.check(page, lh, g["lighthouse_min_score"])
    sec = security_audit.check(site_dir, npm=g["npm_audit"]) if g["security"] else GateResult(name="security", passed=True, skipped=["disabled"])
    if champion_sections is not None and g["visual_diff"]:
        vd = visual_diff.compare(champion_sections, page["sections"], allowed)
    else:
        vd = GateResult(name="visual_diff", passed=True, notes=["no champion to compare with"])
    report = AuditReport(build=build, security=sec, seo_a11y=seo, visual_diff=vd, screenshots=page["screenshots"],
                         latency_s=round(perf_counter() - start, 1))
    return report, page
