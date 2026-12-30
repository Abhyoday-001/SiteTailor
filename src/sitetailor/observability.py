"""Run log (always on), `runs` listing, and opt-in error reporting to a self-hosted GlitchTip.

Nothing leaves the machine unless SITETAILOR_SENTRY_DSN is set; even then events carry only
stage, error type, stack trace (no local variables) and versions: never brief text or file contents."""
import json
import os
import time
import traceback
from functools import wraps
from pathlib import Path

LOG = "run.log.jsonl"


def log_event(run_dir: Path, **fields) -> None:
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    with open(run_dir / LOG, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), **fields}, ensure_ascii=False) + "\n")


def logged(run_dir: Path, stage: str, fn):
    """Wrap a graph node: one line per execution with seconds and outcome; errors also get a stack trace
    and go to GlitchTip if enabled. A human-gate interrupt is logged as waiting, not as a failure."""
    from langgraph.errors import GraphInterrupt

    @wraps(fn)
    def node(state):
        start = time.perf_counter()
        try:
            out = fn(state)
        except GraphInterrupt:
            log_event(run_dir, stage=stage, seconds=round(time.perf_counter() - start, 2), outcome="waiting for human")
            raise
        except Exception as e:
            log_event(run_dir, stage=stage, seconds=round(time.perf_counter() - start, 2), outcome="error",
                      error=f"{type(e).__name__}: {e}"[:500], trace=traceback.format_exc()[-4000:])
            report_error(e, stage)
            raise
        log_event(run_dir, stage=stage, seconds=round(time.perf_counter() - start, 2), outcome="ok")
        return out

    return node


def read_log(run_dir: Path) -> list[dict]:
    path = Path(run_dir) / LOG
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def run_status(events: list[dict]) -> str:
    """Status from the last graph-stage line (model-stage lines carry a `model` key)."""
    stages = [e for e in events if "model" not in e]
    if not stages:
        return "no log"
    last = stages[-1]
    if last["outcome"] == "error":
        return f"failed at {last['stage']}"
    if last["outcome"] == "waiting for human":
        return {"hitl_design_gate": "awaiting design approval", "site_gate": "built, awaiting review"}.get(
            last["stage"], f"waiting at {last['stage']}")
    return {"site_gate": "done"}.get(last["stage"], f"stopped after {last['stage']}")


def list_runs(workspaces: Path, failed_only=False) -> list[tuple[str, str, str]]:
    """(run_id, last change, status), newest first."""
    out = []
    for d in Path(workspaces).iterdir() if Path(workspaces).exists() else []:
        if (d / LOG).exists():
            status = run_status(read_log(d))
            if not failed_only or status.startswith("failed"):
                out.append((d.stat().st_mtime, d.name, status))
    return [(name, time.strftime("%Y-%m-%d %H:%M", time.localtime(t)), s) for t, name, s in sorted(out, reverse=True)]


# --- opt-in error reporting (6b.3) ---

_KEEP = ("exception", "level", "platform", "timestamp", "release", "environment", "event_id", "tags", "sdk")


def scrub(event: dict, _hint=None) -> dict:
    """before_send: keep only what identifies the bug. Drop messages, breadcrumbs, request, user, extra,
    server name and every frame's local variables / source lines (those can hold brief text)."""
    event = {k: v for k, v in event.items() if k in _KEEP}
    for exc in event.get("exception", {}).get("values", []):
        exc["value"] = ""  # exception messages can quote brief or file text; the type and trace remain
        for fr in exc.get("stacktrace", {}).get("frames", []):
            for k in ("vars", "pre_context", "context_line", "post_context"):
                fr.pop(k, None)
    return event


def init_reporting() -> bool:
    """Enable GlitchTip reporting only when SITETAILOR_SENTRY_DSN is set (and sentry-sdk is installed)."""
    dsn = os.environ.get("SITETAILOR_SENTRY_DSN")
    if not dsn:
        return False
    try:
        import sentry_sdk
    except ImportError:
        print("SITETAILOR_SENTRY_DSN is set but sentry-sdk is not installed: pip install -e \".[report]\"")
        return False
    # scrub() is the guarantee (it drops locals, source lines, messages, user, request); the options only
    # stop extra data being collected in the first place.
    sentry_sdk.init(dsn=dsn, before_send=scrub, max_breadcrumbs=0, default_integrations=False,
                    auto_enabling_integrations=False, traces_sample_rate=0)
    return True


def report_error(e: Exception, stage: str) -> None:
    try:
        import sentry_sdk
    except ImportError:
        return
    if sentry_sdk.get_client().is_active():
        with sentry_sdk.new_scope() as scope:
            scope.set_tag("stage", stage)
            sentry_sdk.capture_exception(e)
