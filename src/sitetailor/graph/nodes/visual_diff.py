"""Visual diff: per-section box and colour drift, champion vs challenger. Changes outside the edited sections lose."""
import re
from pathlib import Path

from sitetailor.schemas.audit_report import GateResult

OTHER_PAGE = re.compile(r"(^|-)(projects|menu|catalogue|prices|all-work)-")  # not the home page
TOLERANCE_PX = 4  # sub-pixel rounding and font hinting


def sections_for(site_dir: Path, paths: list[str]) -> set[int] | None:
    """Section indices an edit to these files may change; None = any (page or layout edits)."""
    # ponytail: "intended" = sections of the edited files, not of the issue; a patch that edits the wrong
    # component can restyle it freely. Map issues to sections (axe target -> section) if that shows up in runs.
    if any(not p.startswith("src/components/") for p in paths):
        return None
    page = (Path(site_dir) / "src/pages/index.astro").read_text(encoding="utf-8")
    tags = re.findall(r"^\s*<([A-Z]\w*)", page.split("---", 2)[-1], re.MULTILINE)
    order = [t for t in tags if t not in ("Layout", "Footer")] + [t for t in tags if t == "Footer"]  # DOM order
    edited = {Path(p).stem for p in paths}
    return {i for i, t in enumerate(order) if t in edited}


def _changes(a: dict, b: dict) -> list[str]:
    out = [f"{k} {a['box'][i]}->{b['box'][i]}" for i, k in ((0, "x"), (2, "width"), (3, "height"))
           if abs(a["box"][i] - b["box"][i]) > TOLERANCE_PX]
    return out + [f"{k} {a[k]!r}->{b[k]!r}" for k in ("bg", "color", "heading") if a[k] != b[k]]


def _words(s: dict) -> set[str]:
    return set(re.findall(r"\w+", s.get("text", "").lower()))


def compare(champion: dict, challenger: dict, allowed: set[int] | None) -> GateResult:
    """champion/challenger = browser.inspect()['sections']: {viewport: [section, ...]}.
    `allowed` counts the sections of the home page; a project page has others, and shares only the owner's lists with it.
    Visible text that disappears is always a finding: a fix must not delete the owner's content."""
    findings, notes = [], []
    for viewport, old in champion.items():
        new = challenger.get(viewport, [])
        if [s["key"] for s in old] != [s["key"] for s in new]:
            findings.append(f"{viewport}: sections changed {[s['key'] for s in old]} -> {[s['key'] for s in new]}")
            continue
        for i, (a, b) in enumerate(zip(old, new)):
            if lost := sorted(_words(a) - _words(b)):
                findings.append(f"{viewport} {a['key']}: text removed: {' '.join(lost[:12])}")
            if ch := _changes(a, b):
                (notes if allowed is None or i in allowed or OTHER_PAGE.search(viewport) else findings).append(f"{viewport} {a['key']}: " + ", ".join(ch))
    return GateResult(name="visual_diff", passed=not findings, findings=findings, notes=notes)
