"""Results of build, security, a11y/SEO and visual-diff gates."""
from pydantic import BaseModel


class GateResult(BaseModel):
    name: str
    passed: bool
    findings: list[str] = []  # each one fails the gate and is a candidate issue for the refinement loop
    notes: list[str] = []     # report-only (performance score, moderate advisories, external links)
    skipped: list[str] = []   # tools that could not run, with the reason


class AuditReport(BaseModel):
    build: GateResult
    security: GateResult
    seo_a11y: GateResult
    visual_diff: GateResult
    screenshots: dict[str, str] = {}  # viewport -> png path
    peak_vram_mb: int | None = None
    latency_s: float | None = None

    @property
    def passed(self) -> bool:
        return all(g.passed for g in (self.build, self.security, self.seo_a11y, self.visual_diff))

    def issues(self) -> list[str]:
        """Failing findings, deterministic gates first (build, security, a11y/SEO)."""
        return [f"{g.name}: {f}" for g in (self.build, self.security, self.seo_a11y) for f in g.findings]
