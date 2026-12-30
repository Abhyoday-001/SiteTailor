from sitetailor.schemas.audit_report import AuditReport, GateResult


def _g(name, ok):
    return GateResult(name=name, passed=ok)


def test_audit_passes_only_when_all_gates_pass():
    ok = AuditReport(build=_g("b", True), security=_g("s", True), seo_a11y=_g("a", True), visual_diff=_g("v", True))
    bad = ok.model_copy(update={"security": _g("s", False)})
    assert ok.passed and not bad.passed
