"""Demo mode: saved answers must keep fitting the prompts, schemas and checks. If this fails after a change to those,
record them again: python -m sitetailor.demo"""
import json

import pytest

from sitetailor import cli
from sitetailor.demo import ANSWERS, BRIEF, CHANGES, SavedAnswers, is_demo
from sitetailor.graph.nodes.assembler import assemble
from sitetailor.graph.nodes.changes import customise
from sitetailor.graph.nodes.design_director import propose
from sitetailor.graph.nodes.looks import other_looks
from sitetailor.schemas.brand_brief import BrandBrief


def test_every_saved_answer_still_works_one_after_the_other(tmp_path):
    client = SavedAnswers()
    generate = lambda prompt, **kw: client.generate("any", prompt, **kw)
    brief = BrandBrief.model_validate_json(BRIEF.read_text(encoding="utf-8"))
    first = propose(generate, brief)
    assert len(other_looks(generate, brief, first)) == 2
    site = assemble(brief, first, tmp_path / "site")
    said = [customise(generate, c, site)[1] for c in CHANGES]
    assert not any("edited the code" in x or "NOT done" in x for x in said), said
    assert client.used == {k: len(v) for k, v in json.loads(ANSWERS.read_text(encoding="utf-8")).items()}  # none missing, none left over
    with pytest.raises(ValueError, match="needs a model"):
        customise(generate, "Make it purple", site)


def test_only_demo_runs_use_saved_answers_and_the_gate_stays(monkeypatch, tmp_path):
    assert is_demo(tmp_path / "demo_20261228-120000") and not is_demo(tmp_path / "demo-kitchen-20261228-120000") and not is_demo(None)
    assert isinstance(cli._vram("config/models.yaml", tmp_path / "demo_1").client, SavedAnswers)
    typed = iter(["e", "", "a"])  # editing needs a model; Enter alone never approves
    monkeypatch.setattr("builtins.input", lambda _: next(typed))
    monkeypatch.setattr("webbrowser.open", lambda _: None)
    assert cli._design_decision({"preview_path": "x.html"}, can_edit=False) == {"action": "approve"} and next(typed, None) is None
    typed = iter(["a", "4", "a", "2"])  # three designs: approving asks which one, and only 1 to 3 count
    assert cli._design_decision({"options": [{"preview_path": f"{n}.html"} for n in "123"]}) == {"action": "approve", "choice": 1}
    gate = {"site_dir": "x", "site_edits": [], "build_ok": True}
    typed = iter(["2", "9", ""])
    assert [cli._site_decision(gate, CHANGES) for _ in range(3)] == [{"action": "edit", "request": CHANGES[1]}, {"action": "edit", "request": "9"}, {"action": "done"}]
