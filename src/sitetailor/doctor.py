"""sitetailor doctor: what this computer still needs, and the command that fixes it. Changes nothing."""
import re
import shutil
import sys
from pathlib import Path

from sitetailor.tools.runner import run

NODE = (22, 23, 4)  # what the site template's Astro asks for

SMALL = "qwen3.5:4b"  # scores in docs/learnings.md


def _node() -> str | None:
    if not shutil.which("node"):
        return "not found"
    v = run(["node", "--version"], Path("."), timeout=20).output.strip()
    m = re.match(r"v(\d+)\.(\d+)\.(\d+)", v)
    return None if m and tuple(map(int, m.groups())) >= NODE else f"version {v or 'unknown'} is too old"


def _browser() -> str | None:
    from playwright.sync_api import sync_playwright

    from sitetailor.tools.browser import launch
    try:
        with sync_playwright() as p:
            launch(p).close()
    except Exception as e:  # noqa: BLE001 (whatever stops it from starting is the finding)
        return (str(e).strip().splitlines() or [type(e).__name__])[0][:160]
    return None


def _models(config: str) -> list[tuple[str, str | None, str]]:
    import ollama

    from sitetailor.llm.vram_manager import _norm, load_models
    tags = list(dict.fromkeys(m.tag for m in load_models(config).values()))
    try:
        have = {_norm(m.model) for m in ollama.Client(timeout=5).list().models}
    except Exception:  # noqa: BLE001 (not installed, not running or not answering: the same advice)
        return [("Ollama", "not running", "install it from https://ollama.com/download and start it; then run this check again to see which models are missing")]
    return [("Ollama", None, "")] + [(f"model {t}", None if _norm(t) in have else "not downloaded", f"ollama pull {t}") for t in tags]


def check(config: str) -> tuple[list, list, list]:
    """(needed for everything, needed for your own business, optional), each a list of (name, problem or None, fix)."""
    here = Path("config/models.yaml").exists() and Path("templates/astro-onepage").exists()
    demo = [
        ("project folder", None if here else "not here", "change to the folder you cloned the project into, then run this again"),
        ("Python 3.11 or newer", None if sys.version_info >= (3, 11) else f"this is {sys.version.split()[0]}", "install it from https://www.python.org/downloads"),
        (f"Node.js {'.'.join(map(str, NODE))} or newer", _node(), "install the LTS version from https://nodejs.org"),
        ("npm", None if shutil.which("npm") else "not found", "it comes with Node.js: https://nodejs.org"),
        ("audit tools", None if Path("tools/node/node_modules/lighthouse").exists() else "not installed", "npm ci --prefix tools/node"),
        ("browser for the checks", _browser(), "playwright install chromium"),
    ]
    optional = [("Semgrep", None if shutil.which("semgrep") else "not installed; the built-in rules are used instead", "uv tool install semgrep")]
    return demo, _models(config) if here else [], optional


def advice(config: str) -> str | None:
    """Graphics memory against the standard settings; None when they fit or another model was already chosen."""
    if not config.endswith((".yaml", ".yml")):
        return None
    from sitetailor.llm.vram_manager import gpu_mb
    total = gpu_mb("total")
    if total >= 7500:
        return None
    found = f"This graphics card has {total / 1024:.0f} GB" if total else "No NVIDIA graphics card found (a Mac or another card may still be fast enough)"
    return (f"{found}. The standard model is meant for 8 GB of graphics memory.\n"
            f"  A smaller one that needs about 4 GB, builds sites well and follows change requests less well (10 of 24, the standard one 18):\n"
            f"   ollama pull {SMALL}, then add --model {SMALL} after sitetailor (or set SITETAILOR_MODEL={SMALL}).")


def doctor(config: str) -> bool:
    """Prints the findings; True when the demo can run."""
    demo, ai, optional = check(config)
    for title, found in (("For the demo", demo), ("For a site of your own (uses the AI model)", ai), ("Optional", optional)):
        if found:
            print(f"\n{title}:")
        for name, problem, fix in found:
            print(f"  ok       {name}" if problem is None else f"  {'missing' if found is not optional else 'skipped'}  {name}: {problem}\n             fix: {fix}")
    ready = not any(p for _, p, _ in demo)
    print("\n" + ("Not ready yet: fix the points under \"For the demo\" first." if not ready else
                  "Ready for: sitetailor demo" + ("" if any(p for _, p, _ in ai) else "  and  sitetailor run examples/brief_bakery.json")))
    if tip := advice(config):
        print("\n" + tip)
    return ready
