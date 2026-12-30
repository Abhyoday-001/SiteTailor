"""Security gate: unsafe-code rules (always), Semgrep (if installed), npm audit."""
from pathlib import Path

from sitetailor.schemas.audit_report import GateResult
from sitetailor.tools import scanners

FAIL_SEVERITIES = ("high", "critical")  # npm advisories; moderate/low are reported only


def check(site_dir: Path, npm: bool = True) -> GateResult:
    hits = scanners.unsafe_code(site_dir)
    sg = scanners.semgrep(site_dir)
    skipped = ["semgrep: not installed (the same rules ran in Python)"] if sg is None else []
    hits = list(dict.fromkeys(hits + (sg or [])))  # same rules in both: keep one copy
    findings = [h for h in hits if h.startswith("ERROR")]
    notes = [h for h in hits if not h.startswith("ERROR")]
    if npm:
        adv = scanners.npm_audit(site_dir)
        if "error" in adv:
            skipped.append(f"npm audit: {adv['error'][-200:]}")
        else:
            findings += [f"npm audit: {n} {s} advisories in production dependencies"
                         for s, n in adv.items() if s in FAIL_SEVERITIES]
            notes += [f"npm audit: {n} {s}" for s, n in adv.items() if s not in FAIL_SEVERITIES]
    return GateResult(name="security", passed=not findings, findings=findings, notes=notes, skipped=skipped)
