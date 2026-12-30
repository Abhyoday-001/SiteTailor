"""Run log, `runs` listing, opt-in error reporting that never carries brief text."""
import sqlite3

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver
from test_site_builder import BRIEF, SPEC

from sitetailor import observability as obs
from sitetailor.graph.workflow import build_graph

SECRET = "Family-run eggless bakery"  # brief text that must never reach an error report


def _graph(tmp_path, run, propose):
    conn = sqlite3.connect(tmp_path / f"{run}.sqlite", check_same_thread=False)
    return build_graph(propose, tmp_path / run, SqliteSaver(conn), lambda s: (True, "built"))


def test_forced_failure_is_logged_and_listed(tmp_path):
    def propose(brief, feedback, previous):
        raise RuntimeError(f"model broke on: {brief.business_summary}")

    with pytest.raises(RuntimeError):
        _graph(tmp_path, "bad-run", propose).invoke({"brief": BRIEF.model_dump(), "revisions": []},
                                                    {"configurable": {"thread_id": "bad"}})
    last = obs.read_log(tmp_path / "bad-run")[-1]
    assert last["stage"] == "design_director" and last["outcome"] == "error"
    assert "RuntimeError" in last["error"] and "Traceback" in last["trace"]

    _graph(tmp_path, "ok-run", lambda b, f, p: SPEC).invoke({"brief": BRIEF.model_dump(), "revisions": []},
                                                           {"configurable": {"thread_id": "ok"}})
    assert obs.run_status(obs.read_log(tmp_path / "ok-run")) == "awaiting design approval"
    assert [r[0] for r in obs.list_runs(tmp_path, failed_only=True)] == ["bad-run"]
    assert {r[0] for r in obs.list_runs(tmp_path)} == {"bad-run", "ok-run"}


def test_model_stage_lines_carry_model_time_and_vram(tmp_path):
    from test_vram_manager import FakeClient

    from sitetailor.llm.vram_manager import ModelConfig, VramManager
    vram = VramManager(FakeClient(), {"design": ModelConfig("qwen3:8b")}, tmp_path)
    with vram.stage("design", "design") as generate:
        generate("hi")
    line = obs.read_log(tmp_path)[0]
    assert line["model"] == "qwen3:8b" and line["calls"] == 1 and line["outcome"] == "ok" and "peak_vram_mb" in line


def test_no_dsn_means_nothing_is_sent(monkeypatch):
    monkeypatch.delenv("SITETAILOR_SENTRY_DSN", raising=False)
    assert obs.init_reporting() is False


def test_reported_event_has_no_brief_text(monkeypatch):
    sentry_sdk = pytest.importorskip("sentry_sdk")
    from sentry_sdk.transport import Transport

    sent = []

    class Capture(Transport):
        def capture_envelope(self, envelope):
            sent.extend(item.payload.json for item in envelope.items if item.payload.json)

    monkeypatch.setenv("SITETAILOR_SENTRY_DSN", "http://public@127.0.0.1:9/1")
    assert obs.init_reporting()
    sentry_sdk.get_client().transport = Capture()
    try:
        def build(state):
            brief_text = state["summary"]  # a local holding brief text: must not be sent
            raise ValueError(f"cannot render {brief_text}")
        with pytest.raises(ValueError):
            obs.logged(".", "build", build)({"summary": SECRET})
        sentry_sdk.flush()
    finally:
        sentry_sdk.get_client().close()
        sentry_sdk.init()  # back to a disabled client
        (__import__("pathlib").Path(obs.LOG)).unlink(missing_ok=True)
    assert sent, "an event should have been captured"
    blob = str(sent)
    assert SECRET not in blob and "ValueError" in blob and "'stage': 'build'" in blob


def test_dsn_is_validated_and_rebuilt():
    from sitetailor.graph.nodes.assembler import store_endpoint
    assert store_endpoint(None) is None
    assert store_endpoint("https://abc123@glitchtip.local:8000/7") == \
        "https://glitchtip.local:8000/api/7/store/?sentry_version=7&sentry_key=abc123"
    for bad in ["javascript:alert(1)", "https://k@h/notanumber", "https://a\"b@h/1", "https://k@h\"/1", "ftp://k@h/1"]:
        with pytest.raises(ValueError):
            store_endpoint(bad)


def test_site_reports_errors_only_with_a_dsn(tmp_path):
    import http.server
    import json
    import shutil
    import threading

    from playwright.sync_api import sync_playwright
    from test_audits import needs_node

    from sitetailor.graph.nodes.assembler import TEMPLATE, assemble, build_site
    from sitetailor.tools.browser import launch, serve
    if needs_node.args[0]:
        pytest.skip("template node_modules missing")

    got = []

    class Sink(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            got.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass

    sink = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Sink)
    threading.Thread(target=sink.serve_forever, daemon=True).start()
    try:
        sites = {}
        for name, dsn in [("with", f"http://k3y@127.0.0.1:{sink.server_address[1]}/4"), ("without", None)]:
            s = assemble(BRIEF.model_copy(update={"error_dsn": dsn}), SPEC, tmp_path / name)
            shutil.copytree(TEMPLATE / "node_modules", s / "node_modules", symlinks=True)
            assert build_site(s)[0]
            sites[name] = s / "dist"
        page_without = (sites["without"] / "index.html").read_text(encoding="utf-8")
        assert "sentry" not in page_without and "error_report" not in page_without and "reported" not in page_without
        with sync_playwright() as p, serve(sites["with"]) as url:
            b = launch(p)
            page = b.new_page()
            page.goto(url)
            page.evaluate("setTimeout(() => { throw new TypeError('deliberate test error') }, 0)")
            page.wait_for_timeout(1500)
            b.close()
    finally:
        sink.shutdown()
    assert len(got) == 1
    path, event = got[0]
    assert path == "/api/4/store/?sentry_version=7&sentry_key=k3y"
    assert event["exception"]["values"][0] == {"type": "TypeError", "value": "Uncaught TypeError: deliberate test error"}
    assert SECRET not in json.dumps(event) and "user" not in event


def test_benchmark_reads_scores_and_builds_the_table():
    from sitetailor.benchmarks.evaluator import scores, table
    from sitetailor.schemas.audit_report import AuditReport, GateResult
    g = {n: GateResult(name=n, passed=True) for n in ("build", "security", "visual_diff")}
    seo = GateResult(name="seo_a11y", passed=True, notes=["lighthouse performance 88 (report only)",
                                                          "lighthouse seo 100 accessibility 96"])
    assert scores(AuditReport(seo_a11y=seo, **g)) == {"performance": 88, "seo": 100, "accessibility": 96}
    ok = {"passed": True, "issues": 0, "accessibility": 100}
    bad = {"passed": False, "issues": 4, "accessibility": 90}
    t = table([{"id": "a", "pipeline": {"first_pass": bad, "final": ok, "seconds": 60}, "baseline": {"final": bad, "seconds": 30}},
               {"id": "b", "pipeline": {"error": "boom"}, "baseline": {"final": ok, "seconds": 30}}])
    assert "| All gates pass | 0/1 | 1/1 | 1/2 |" in t and "crashed runs: b" in t
