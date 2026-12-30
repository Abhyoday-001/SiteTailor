"""Three designs to choose from: same words, clearly different pages, and only the chosen one is built."""
import json
import sqlite3

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from test_design_workflow import BRIEF, GOOD

from sitetailor.graph.nodes.looks import other_looks, same_words
from sitetailor.graph.workflow import build_graph
from sitetailor.schemas.design_spec import (
    COMPOSITIONS,
    DesignSpec,
    design_problems,
    other_layouts,
)
from sitetailor.schemas.translation import page_copy, translated

FIRST = DesignSpec(**GOOD)


def look(primary, heading):
    return {"palette": {"surface": "#F8F0FF", "ink": "#777777", "primary": primary, "accent": "#D0A040", "muted": "#DDDDDD"},
            "typography": {"heading": heading, "body": "Lora", "scale_ratio": 1.25}, "radius_px": 4, "rationale": "Fresh and quiet for your cakes."}


def answers(*pairs):
    left = [json.dumps({"looks": [look(*a), look(*b)]}) for a, b in pairs]
    prompts = []
    return prompts, lambda prompt, **kw: prompts.append(prompt) or left.pop(0)


@pytest.mark.parametrize("art", [*COMPOSITIONS, "none"])
@pytest.mark.parametrize("photo", [True, False])
def test_every_trade_gets_three_pages_that_differ_and_pass(art, photo):
    pages = [FIRST.model_copy(update={"artwork": art}), *other_layouts(FIRST.model_copy(update={"artwork": art}), photo)]
    assert len(pages) == 3
    for part in ("hero", "services"):
        assert len({s.kind for p in pages for s in p.sections if s.kind.startswith(part)}) == 3
    assert len({p.hero_background for p in pages}) == 3
    for p in pages:
        assert design_problems(p, BRIEF) == design_problems(FIRST, BRIEF) == []
        assert sorted(s.headline for s in p.sections) == sorted(s.headline for s in FIRST.sections)
        assert [s.kind for s in p.sections][-2:] == ["contact", "footer"]


def test_looks_too_like_another_are_asked_again_and_good_ones_are_kept():
    prompts, generate = answers((("#2F6B9F", "Bitter"), ("#94500F", "Rubik")), (("#2F6B9A", "Aleo"), ("#7A2F9F", "Bitter")), (("#2F9F4A", "Rubik"), ("#9F2F2F", "Aleo")))
    b, c = other_looks(generate, BRIEF, FIRST)
    assert [s.style.typography.heading for s in (b, c)] == ["Bitter", "Rubik"] and len(prompts) == 3
    assert "#94500F is too close" in prompts[1] and "Bitter is already used" in prompts[2]
    assert design_problems(b, BRIEF) == [] and b.style.palette.surface != "#F8F0FF"  # readable, and large areas stay neutral


def test_the_model_failing_leaves_what_there_is():
    assert other_looks(lambda *a, **k: "no", BRIEF, FIRST) == []
    _, generate = answers(*[(("#94500F", "Bitter"), ("#94500F", "Rubik"))] * 3)
    assert len(other_looks(generate, BRIEF, FIRST)) == 2  # alike in colour, still two other pages


def test_translations_follow_their_words():
    other = other_layouts(FIRST)[0]
    first = FIRST.model_copy(update={"sections": [*FIRST.sections[:2], FIRST.sections[1].model_copy(update={"kind": "about", "headline": "About", "items": []}), *FIRST.sections[2:]]})
    other = other_layouts(first)[0]
    texts = {"hi": {k: f"hi {v}" for k, v in page_copy(BRIEF, first).items()}}
    made = same_words(BRIEF, first, other, texts)["hi"]
    assert made != texts["hi"] and set(made) == set(page_copy(BRIEF, other))
    assert all(t.headline == f"hi {s.headline}" for s, t in zip(other.sections, translated(other, made).sections, strict=True))


def test_only_the_chosen_design_goes_on(tmp_path):
    cfg, asked = {"configurable": {"thread_id": "t"}}, []

    def propose(brief, feedback, previous):
        asked.append(previous)
        return previous or FIRST

    g = build_graph(propose, tmp_path / "run", SqliteSaver(sqlite3.connect(tmp_path / "cp.sqlite", check_same_thread=False)),
                    lambda site: (True, ""), looks_fn=lambda b, s: other_layouts(s))
    gate = g.invoke({"brief": BRIEF.model_dump(), "revisions": []}, cfg)["__interrupt__"][0].value
    assert len(gate["options"]) == 3 and not (tmp_path / "run/site").exists()
    gate = g.invoke(Command(resume={"action": "edit", "feedback": "darker", "choice": 1}), cfg)["__interrupt__"][0].value
    assert asked[1].model_dump() == other_layouts(FIRST)[0].model_dump() and len(gate["options"]) == 1
    g.invoke(Command(resume={"action": "approve"}), cfg)
    assert "HeroEditorial" in (tmp_path / "run/site/src/pages/index.astro").read_text(encoding="utf-8")
    other = {"configurable": {"thread_id": "t2"}}
    g.invoke({"brief": BRIEF.model_dump(), "revisions": []}, other)
    with pytest.raises(ValueError, match="which design"):
        g.invoke(Command(resume={"action": "approve"}), other)
