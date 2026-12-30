import json
import sqlite3

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from sitetailor.assets.ui_primitives import menu
from sitetailor.graph.nodes.design_director import (
    DesignError,
    propose,
    render_preview,
)
from sitetailor.graph.workflow import build_graph
from sitetailor.schemas.brand_brief import BrandBrief
from sitetailor.schemas.design_spec import (
    DesignSpec,
    design_problems,
    repair,
    repair_contrast,
)

BRIEF = BrandBrief(company_name="Kesar <Bakehouse>", business_summary="Eggless cakes",
                   location="Ahmedabad", theme="warm")


def _items(*titles):
    return [{"source": "Eggless cakes", "title": t, "detail": "Baked to order in our kitchen.", "icon": "cake"} for t in titles]


GOOD = {
    "rationale": "Warm saffron tones for a family bakery.",
    "style": {
        "palette": {"surface": "#FFF8EE", "ink": "#2B1D14", "primary": "#8F4A12",
                    "accent": "#2F6B4F", "muted": "#7A6A5C"},
        "typography": {"heading": "Fraunces", "body": "Inter", "scale_ratio": 1.25},
        "radius_px": 8, "spacing_unit_px": 8,
    },
    "sections": [{"kind": "hero-split", "headline": "Baked fresh every morning",
                  "body": "Eggless cakes, nankhatai and khari from our family kitchen in Navrangpura."},
                 {"kind": "services-list", "headline": "Cakes to order",
                  "body": "Birthday and wedding cakes made to your design, plus daily bakes.",
                  "items": _items("Custom eggless cakes", "Nankhatai and khari")},
                 {"kind": "contact", "headline": "Order a cake",
                  "body": "Call or drop by the shop and we will plan your cake together."},
                 {"kind": "footer", "headline": "Kesar Bakehouse"}],
}


def with_(path, value):
    d = json.loads(json.dumps(GOOD))
    *keys, last = path
    target = d
    for k in keys:
        target = target[k]
    target[last] = value
    return d


def test_good_design_has_no_problems():
    assert design_problems(DesignSpec(**GOOD)) == []


def test_first_real_run_issues_are_flagged():
    # issues seen in the first real qwen3.5:9b run: orange button, duplicate services, empty copy, gallery w/o photos
    d = with_(["style", "palette", "primary"], "#E85D04")
    d["sections"] = [d["sections"][0] | {"body": ""}, {"kind": "gallery", "headline": "Our bakes"},
                     {"kind": "services-grid", "headline": "Specials"}, *d["sections"][1:]]
    problems = " ".join(design_problems(DesignSpec(**d), BRIEF))
    for word in ("button", "only one services", "body copy", "no gallery"):
        assert word in problems
    assert design_problems(DesignSpec(**GOOD), BRIEF) == []


def test_invented_facts_are_flagged_but_supplied_ones_pass():
    # second real run: footer invented an address/phone/hours and a testimonial quoted "Anjali"
    d = json.loads(json.dumps(GOOD))
    d["sections"].insert(2, {"kind": "testimonial", "headline": "Neighbours love us",
                             "body": "'Best eggless cake in the city,' says Anjali, a local resident."})
    d["sections"][-1]["body"] = "12 Main Road, Ahmedabad - 380009 | +91 98765 XXXXX"
    problems = " ".join(design_problems(DesignSpec(**d), BRIEF))
    for word in ("never invent reviews", "380009", "placeholder"):
        assert word in problems
    real = BRIEF.model_copy(update={"contact_details": "12 Main Road, Ahmedabad 380009",
                                    "testimonials": ["Best eggless cake in the city - Anjali"]})
    d["sections"][-1]["body"] = "12 Main Road, Ahmedabad - 380009"
    assert design_problems(DesignSpec(**d), real) == []


def test_font_weight_suffix_is_stripped():
    d = with_(["style", "typography", "heading"], "Noto Serif Gujarati: 400")
    assert DesignSpec(**d).style.typography.heading == "Noto Serif Gujarati"


def test_low_contrast_and_structure_are_flagged():
    d = with_(["style", "palette", "ink"], "#EEE5D8")
    d["sections"] = [{"kind": "about", "headline": "xyz"}] * 4
    problems = " ".join(design_problems(DesignSpec(**d)))
    for word in ("contrast", "hero", "contact", "footer"):
        assert word in problems


def test_propose_retries_with_errors_then_succeeds():
    no_contact = json.loads(json.dumps(GOOD))
    no_contact["sections"][2]["kind"] = "about"
    replies = iter(["not json", json.dumps(no_contact), json.dumps(GOOD)])
    prompts = []

    def generate(prompt, **kw):
        prompts.append(prompt)
        return next(replies, "{}")  # then the rewrite of unsupported copy

    assert propose(generate, BRIEF).rationale.startswith("Warm")
    assert "contact section is required" in prompts[2] and "problems" in prompts[1]
    assert "Your previous answer" in prompts[2] and "Section menu" in prompts[0]


def test_low_contrast_palette_is_repaired_keeping_hue():
    # real runs: muted on cream at 1.1-2.2, white on orange/terracotta at 3.0-3.9
    d = with_(["style", "palette", "primary"], "#E85D04")
    d["style"]["palette"]["muted"] = "#E8DCCB"
    fixed = repair_contrast(DesignSpec(**d))
    assert design_problems(fixed) == []
    assert fixed.style.palette.primary != "#E85D04" and fixed.style.palette.surface == "#FFF8EE"
    dark = with_(["style", "palette", "surface"], "#14110F")  # dark theme: colours get lighter
    dark["style"]["palette"].update(ink="#3A3330", primary="#2E1A0A", muted="#2A2522")
    assert not [p for p in design_problems(repair_contrast(DesignSpec(**dark))) if "contrast" in p and "button" not in p]


def test_extra_hero_and_services_are_dropped_keeping_the_first():
    # real run: hero-centered + hero-split + hero-editorial, three tries in a row
    d = json.loads(json.dumps(GOOD))
    d["sections"].insert(1, {"kind": "hero-centered", "headline": "Second hero", "body": "x"})
    d["sections"].insert(3, {"kind": "services-grid", "headline": "Dup", "body": "y"})
    fixed = repair(DesignSpec(**d))
    assert [s.kind for s in fixed.sections] == ["hero-split", "services-list", "contact", "footer"]
    assert fixed.sections[0].headline == "Baked fresh every morning" and design_problems(fixed) == []


def test_services_need_separate_offerings_and_small_grids_become_lists():
    # real run: services-grid body was one sentence listing everything -> a single card
    d = json.loads(json.dumps(GOOD))
    d["sections"][1] = {"kind": "services-grid", "headline": "Our craft",
                        "body": "We make sourdough, nankhatai, khari, birthday cakes and wedding cakes for you."}
    assert any("needs `items`" in p for p in design_problems(DesignSpec(**d)))
    d["sections"][1]["items"] = _items("Sourdough", "Eggless cakes")
    fixed = repair(DesignSpec(**d))
    assert fixed.sections[1].kind == "services-list" and design_problems(fixed) == []


def test_invented_numbers_in_items_are_flagged():
    d = json.loads(json.dumps(GOOD))
    d["sections"][1]["items"] = _items("Cakes from Rs 450", "Khari 250 g packs")
    problems = " ".join(design_problems(DesignSpec(**d), BRIEF))
    assert "'450'" in problems and "'250'" in problems  # 3-digit prices/weights slipped through before
    d["sections"][1]["items"] = _items("Call 98765 43210 to order", "Khari")
    assert any("98765 43210" in p for p in design_problems(DesignSpec(**d), BRIEF))


def test_rationale_about_what_it_avoids_is_flagged():
    # real runs: "avoiding the sterile look of standard templates", "without ... purple gradients"
    d = with_(["rationale"], "Terracotta accents, avoiding the sterile look of standard templates.")
    assert any("rationale mentions" in p for p in design_problems(DesignSpec(**d)))


def test_menu_hides_sections_the_brief_cannot_support():
    m = menu(BRIEF)
    assert "testimonial" not in m and "gallery" not in m and "contact" in m
    full = BRIEF.model_copy(update={"testimonials": ["Great - Ravi"], "media_paths": ["a.jpg"]})
    assert "testimonial" in menu(full) and "gallery" in menu(full)


def test_propose_gives_up_after_cap():
    with pytest.raises(DesignError):
        propose(lambda p, **kw: "{}", BRIEF, max_tries=2)


def test_edit_prompt_includes_previous_and_feedback():
    seen = []
    propose(lambda p, **kw: seen.append(p) or json.dumps(GOOD), BRIEF,
            feedback="greener palette", previous=DesignSpec(**GOOD))
    assert "greener palette" in seen[0] and "#8F4A12" in seen[0]


def test_preview_escapes_text():
    html = render_preview(BRIEF, DesignSpec(**GOOD))
    assert "Kesar &lt;Bakehouse&gt;" in html and "Fraunces" in html


class FakeDesigner:
    def __init__(self):
        self.calls = []

    def __call__(self, brief, feedback, previous):
        self.calls.append((feedback, previous is not None))
        return DesignSpec(**GOOD)


def _graph(tmp_path, designer):
    conn = sqlite3.connect(tmp_path / "cp.sqlite", check_same_thread=False)
    return build_graph(designer, tmp_path / "run", SqliteSaver(conn), lambda site: (True, "built"))


CFG = {"configurable": {"thread_id": "t1"}}
START = {"brief": BRIEF.model_dump(), "revisions": []}


def test_pauses_at_gate_with_preview(tmp_path):
    out = _graph(tmp_path, FakeDesigner()).invoke(START, CFG)
    payload = out["__interrupt__"][0].value
    assert payload["preview_path"].endswith("preview-v1.html")
    assert (tmp_path / "run" / "preview-v1.html").exists()


def test_edit_loops_back_then_approve(tmp_path):
    d = FakeDesigner()
    g = _graph(tmp_path, d)
    g.invoke(START, CFG)
    out = g.invoke(Command(resume={"action": "edit", "feedback": "shorter hero"}), CFG)
    assert out["__interrupt__"][0].value["preview_path"].endswith("preview-v2.html")
    assert d.calls == [(None, False), ("shorter hero", True)]
    g.invoke(Command(resume={"action": "approve"}), CFG)
    s = g.get_state(CFG).values
    assert s["status"] == "approved" and s["revisions"] == ["shorter hero"]


def test_reject_ends_run(tmp_path):
    g = _graph(tmp_path, FakeDesigner())
    g.invoke(START, CFG)
    g.invoke(Command(resume={"action": "reject"}), CFG)
    assert g.get_state(CFG).values["status"] == "rejected" and not g.get_state(CFG).next


def test_resume_after_restart(tmp_path):
    _graph(tmp_path, FakeDesigner()).invoke(START, CFG)
    d2 = FakeDesigner()
    g2 = _graph(tmp_path, d2)  # new process: fresh graph, same checkpoint DB
    g2.invoke(Command(resume={"action": "approve"}), CFG)
    assert g2.get_state(CFG).values["status"] == "approved" and d2.calls == []


def test_unknown_font_families_are_rejected():
    d = json.loads(json.dumps(GOOD))
    d["style"]["typography"].update(heading="Source Serif 3", body="Hind Vadlana")
    problems = " ".join(design_problems(DesignSpec(**d)))
    assert "'Source Serif 3'" in problems and "'Hind Vadlana'" in problems and "Source Serif 4" in problems


def test_wording_failures_are_repaired_in_code_not_re_asked():
    d = json.loads(json.dumps(GOOD))
    d["rationale"] = "Warm terracotta suits a family bakery. It avoids the generic template look. Cream reads as fresh."
    for s in d["sections"]:
        if s["kind"] == "contact":
            s["body"] = "Visit us."
    spec = repair(DesignSpec(**d), BRIEF)
    assert "generic" not in spec.rationale and spec.rationale.startswith("Warm terracotta")
    contact = next(s for s in spec.sections if s.kind == "contact")
    assert contact.body.startswith("Visit us.") and BRIEF.company_name in contact.body
    assert design_problems(spec, BRIEF) == []
