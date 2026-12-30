"""SEO / accessibility gate: axe-core, Lighthouse (SEO + accessibility scores), links, console, fonts."""
from sitetailor.schemas.audit_report import GateResult


def check(page: dict, lh: dict | None, min_score: int = 90) -> GateResult:
    """page = browser.inspect() report with axe results under extra[viewport]; lh = scanners.lighthouse()."""
    findings, notes, skipped = [], [], []
    seen = set()
    for viewport, violations in page["extra"].items():
        for v in violations:
            if v["id"] not in seen:  # same rule at both viewports -> once
                seen.add(v["id"])
                findings.append(f"axe {v['id']} ({v['impact']}, {viewport}): {v['help']} at {'; '.join(v['targets'])}")
    findings += [f"broken link {b}" for b in page["broken_links"]]
    findings += [f"console error: {e}" for e in page["console_errors"]]
    findings += [f"failed request: {r}" for r in page["failed_requests"]]
    findings += [f"font did not load: {f}" for f in page["missing_fonts"]]
    notes += [f"external link (not checked): {x}" for x in page["external_links"]]
    if lh is None:
        skipped.append("lighthouse: disabled")
    elif "error" in lh:
        skipped.append(f"lighthouse: {lh['error'][-200:]}")
    else:
        for cat in ("seo", "accessibility"):
            if lh["scores"][cat] < min_score:
                findings.append(f"lighthouse {cat} {lh['scores'][cat]} < {min_score}: " +
                                "; ".join(f for f in lh["failing"] if f.startswith(cat)))
        notes.append(f"lighthouse performance {lh['scores']['performance']} (report only)")
        notes.append(f"lighthouse seo {lh['scores']['seo']} accessibility {lh['scores']['accessibility']}")
    return GateResult(name="seo_a11y", passed=not findings, findings=findings, notes=notes, skipped=skipped)
