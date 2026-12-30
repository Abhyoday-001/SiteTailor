"""The setup check: every missing piece gets its own message and its own fix."""
import json
from types import SimpleNamespace

import ollama
import pytest

from sitetailor import doctor as d
from sitetailor.llm.vram_manager import load_models

CONFIG = "config/models.yaml"


@pytest.fixture
def complete(monkeypatch):
    """A computer that has everything, so that each test can take one piece away."""
    models = [SimpleNamespace(model=m.tag) for m in load_models(CONFIG).values()]
    monkeypatch.setattr(ollama, "Client", lambda **kw: SimpleNamespace(list=lambda: SimpleNamespace(models=models)))
    monkeypatch.setattr(d.shutil, "which", lambda name: name)
    monkeypatch.setattr(d, "run", lambda *a, **kw: SimpleNamespace(output="v24.1.0\n"))
    monkeypatch.setattr(d, "_browser", lambda: None)
    real = d.Path.exists
    monkeypatch.setattr(d.Path, "exists", lambda p: True if p.name == "lighthouse" else real(p))
    return SimpleNamespace(models=models, patch=monkeypatch)


def _missing(capsys):
    ready = d.doctor(CONFIG)
    out = capsys.readouterr().out
    return ready, [x.split("missing  ")[1] for x in out.splitlines() if "missing  " in x], out


def test_a_complete_computer_is_ready_for_both(complete, capsys):
    ready, missing, out = _missing(capsys)
    assert ready and not missing and "sitetailor demo  and  sitetailor run" in out


@pytest.mark.parametrize(("gone", "name", "fix"), [
    ("node", "Node.js 22.23.4 or newer: not found", "nodejs.org"), ("npm", "npm: not found", "nodejs.org")])
def test_missing_programs(complete, capsys, gone, name, fix):
    complete.patch.setattr(d.shutil, "which", lambda x: None if x == gone else x)
    ready, missing, out = _missing(capsys)
    assert not ready and missing == [name] and fix in out


def test_old_node_missing_tools_and_no_browser(complete, capsys):
    complete.patch.setattr(d, "run", lambda *a, **kw: SimpleNamespace(output="v22.23.3\n"))
    assert _missing(capsys)[1] == ["Node.js 22.23.4 or newer: version v22.23.3 is too old"]
    complete.patch.setattr(d, "run", lambda *a, **kw: SimpleNamespace(output="v22.23.4\n"))
    complete.patch.setattr(d, "_browser", lambda: "Executable doesn't exist")
    ready, missing, out = _missing(capsys)
    assert not ready and missing == ["browser for the checks: Executable doesn't exist"] and "playwright install chromium" in out
    complete.patch.setattr(d, "_browser", lambda: None)
    complete.patch.setattr(d.Path, "exists", lambda p: p.name != "lighthouse")
    ready, missing, out = _missing(capsys)
    assert not ready and missing == ["audit tools: not installed"] and "npm ci --prefix tools/node" in out


def test_without_a_model_the_demo_still_works(complete, capsys):
    gone = complete.models[-1].model
    complete.models[:] = [m for m in complete.models if m.model != gone]
    ready, missing, out = _missing(capsys)
    assert ready and missing == [f"model {gone}: not downloaded"] and f"ollama pull {gone}" in out and "sitetailor run" not in out
    def refused(**kw):
        raise ConnectionError("no server")
    complete.patch.setattr(ollama, "Client", refused)
    ready, missing, out = _missing(capsys)
    assert ready and missing == ["Ollama: not running"] and "ollama.com/download" in out


@pytest.mark.parametrize(("total", "config", "says"), [
    (8188, CONFIG, None), (6144, CONFIG, "has 6 GB"), (0, CONFIG, "No NVIDIA"), (6144, "qwen3.5:4b", None)])
def test_a_small_card_gets_the_smaller_model(monkeypatch, total, config, says):
    monkeypatch.setattr("sitetailor.llm.vram_manager.gpu_mb", lambda what: total)
    tip = d.advice(config)
    assert tip is None if says is None else says in tip and "ollama pull qwen3.5:4b" in tip


def test_outside_the_project_folder(complete, capsys, tmp_path):
    complete.patch.chdir(tmp_path)
    ready, missing, _ = _missing(capsys)
    assert not ready and missing == ["project folder: not here"]


def test_the_node_version_is_the_one_the_template_asks_for():
    lock = json.loads(d.Path("templates/astro-onepage/package-lock.json").read_text(encoding="utf-8"))
    assert lock["packages"]["node_modules/astro"]["engines"]["node"] == ">=" + ".".join(map(str, d.NODE))


def test_lighthouse_uses_chromium_when_chrome_is_not_installed(monkeypatch):
    from sitetailor.tools import scanners
    from sitetailor.tools.runner import RunResult
    used = []
    def run(cmd, cwd, timeout=0, extra_env=None):
        used.append(extra_env)
        return RunResult(cmd, 0, json.dumps({"categories": {c: {"score": 1, "auditRefs": []} for c in ("seo", "accessibility")}, "audits": {}})) if extra_env else RunResult(cmd, 1, "Runtime error encountered: No Chrome installations found.")
    monkeypatch.setattr(scanners, "run", run)
    assert scanners.lighthouse("http://127.0.0.1/") == {"scores": {"seo": 100, "accessibility": 100}, "failing": []}
    assert used[0] is None and "chrom" in used[1]["CHROME_PATH"].lower()
