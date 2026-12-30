"""Neutral areas unless the owner asks for colour, the owner's own service sentences, questions before the design."""
import json
import re

import pytest
from test_design_workflow import BRIEF, GOOD, with_

from sitetailor.graph.nodes.assembler import index_astro
from sitetailor.graph.nodes.design_director import propose
from sitetailor.intake import complete
from sitetailor.schemas.brand_brief import BrandBrief
from sitetailor.schemas.claims import tidy
from sitetailor.schemas.design_spec import (
    DesignSpec,
    contrast,
    design_problems,
    repair,
    tint,
)


def _spread(colour):
    rgb = [int(colour[i:i + 2], 16) for i in (1, 3, 5)]
    return max(rgb) - min(rgb)


def _orange(surface="#FF6B00", ink="#3D1B00"):
    d = with_(["style", "palette", "surface"], surface)
    d["style"]["palette"].update(ink=ink, primary="#FF6B00")
    d["hero_background"] = "brand"
    return d


@pytest.mark.parametrize("surface,ink", [("#FF6B00", "#3D1B00"), ("#FFF1DC", "#3D1B00"), ("#0B1226", "#F4E3B8"), ("#808080", "#000000")])
def test_large_areas_are_neutral_and_readable_by_default(surface, ink):
    spec = repair(DesignSpec(**_orange(surface, ink)), BRIEF)
    p = spec.style.palette
    assert spec.hero_background == "tint" and _spread(p.surface) <= 7 and _spread(tint(p)) <= 9
    assert contrast(p.surface, "#FFFFFF") < 1.3 or contrast(p.surface, "#000000") < 1.5
    assert _spread(p.primary) > 100  # buttons and icons keep their colour
    assert not [x for x in design_problems(spec, BRIEF) if "contrast" in x]


def test_the_owner_can_ask_for_colour_in_the_brief_or_at_the_gate():
    def answer(prompt, **kw):
        asked.append(kw["schema"]["properties"].get("hero_background", {}).get("enum"))
        return json.dumps(_orange("#FFF8EE"))
    calm, bold = ["tint", "plain", "dark"], ["brand", "tint", "plain", "dark"]
    for brief, feedback, enum, background in (
            (BRIEF, None, calm, "tint"), (BRIEF.model_copy(update={"bold_colour": True}), None, bold, "brand"),
            (BRIEF, "shorter hero", calm, "tint"), (BRIEF, "Make the top bright orange", bold, "brand")):
        asked = []
        spec = propose(answer, brief, feedback, DesignSpec(**GOOD) if feedback else None)
        assert (asked[0], spec.hero_background) == (enum, background)


def test_the_owners_service_sentences_are_shown_as_written():
    services = [{"name": "Rye loaves", "detail": "Baked at 5 am."}, {"name": "Wedding cakes", "detail": "Up to 7 tiers, tasted by you first."},
                {"name": "Catering", "detail": ""}]
    brief = BrandBrief(**{**BRIEF.model_dump(), "services": services})
    spec = propose(lambda p, **kw: json.dumps(GOOD), brief)
    items = next(s.items for s in spec.sections if s.kind.startswith("services"))
    assert [(i.title, i.detail) for i in items] == [(s["name"], s["detail"]) for s in services]
    with pytest.raises(ValueError, match="at least two"):
        BrandBrief(**{**BRIEF.model_dump(), "services": services[:1]})


def test_dark_pages_have_no_light_contact_band_and_editorial_lists_the_services():
    d = with_(["style", "palette", "surface"], "#101010")
    d["style"]["palette"].update(ink="#F5F5F5")
    d["sections"][0]["kind"] = "hero-editorial"
    page = index_astro(repair(DesignSpec(**d), BRIEF))
    assert not re.search(r"<Contact[^\n]* dark />", page) and 'services={[{"title"' in page
    assert re.search(r"<Contact[^\n]* dark />", index_astro(repair(DesignSpec(**GOOD), BRIEF)))


def test_questions_fill_only_the_gaps(tmp_path):
    (tmp_path / "b.png").write_bytes(b"\x89PNG1")
    (tmp_path / "a.jpg").write_bytes(b"\xff\xd8\xff1")
    (tmp_path / "notes.txt").write_text("x")
    replies = iter(["Cakes", "Eggless, for birthdays.", "", "Khari", "", "", "Asha bakes, Ravi delivers.", "nowhere", f'"{tmp_path}"', "Call 98", "Great - Ravi", ""])
    bare = BrandBrief(company_name="Kesar", business_summary="A bakery.", location="Pune", theme="warm")
    full = complete(bare, ask=lambda q: next(replies), say=lambda *a: None)
    assert [(s.name, s.detail) for s in full.services] == [("Cakes", "Eggless, for birthdays."), ("Khari", "")]
    assert [p[-5:] for p in full.media_paths] == ["a.jpg", "b.png"] and full.testimonials == ["Great - Ravi"]
    assert full.contact_details == "Call 98" and full.about == "Asha bakes, Ravi delivers."
    assert complete(full, ask=lambda q: pytest.fail(q)) == full  # nothing is asked twice
    assert complete(bare, ask=lambda q: "", say=lambda *a: None) == bare


def test_tidy_repairs_poor_copy_and_leaves_good_copy_alone():
    brief = BrandBrief(company_name="Bowlful", business_summary="Kitchen delivering healthy rice and noodle bowls with build-your-own options and family catering.",
                       location="Sector 29, Pune", theme="caring, bright, techy")
    def item(source, title):
        return {"source": source, "title": title, "detail": "", "icon": "soup"}
    d = json.loads(json.dumps(GOOD))
    d["sections"] = [
        {"kind": "hero-centered", "headline": "Bowls for your family", "body": "Kitchen delivering healthy rice and noodle bowls."},
        {"kind": "about", "headline": "Sectors 29", "body": "Kitchen delivering healthy rice and noodle bowls."},
        {"kind": "services-grid", "headline": "Bright techy", "body": "", "items": [
            item("rice and noodle bowls", "Information"), item("healthy rice and noodle", "Healthy rice and noodle"), item("family catering", "Family catering")]},
        {"kind": "contact", "headline": "Caring care", "body": "Bowlful\nSector 29, Pune\nServices: bowls"},
        {"kind": "footer", "headline": "Bowlful"}]
    spec = tidy(DesignSpec(**d), brief)
    assert [s.headline for s in spec.sections] == ["Bowls for your family", "About us", "What we offer", "Get in touch", "Bowlful"]
    assert (spec.sections[2].kind, [i.title for i in spec.sections[2].items]) == ("services-list", ["Rice and noodle bowls", "Family catering"])
    assert "\n" not in spec.sections[3].body and tidy(spec, brief) == spec
    assert tidy(DesignSpec(**d), brief, ("Caring care",)).sections[3].headline == "Caring care"  # the owner accepted it


@pytest.mark.parametrize("contact, url", [
    ("Phone: +91 98765 43210", "tel:+919876543210"), ("Mon-Sat 10:00-19:00, call (079) 2640 1234", "tel:07926401234"),
    ("Mon-Sat 10:00-19:00", None), ("12-3 MG Road, Ahmedabad 380009", None), ("GSTIN 24ABCDE1234F1Z5", None), (None, None)])
def test_the_main_button_calls_the_owners_number(contact, url):
    b = BrandBrief(company_name="Kesar", business_summary="A bakery.", location="Pune", theme="warm", contact_details=contact)
    assert (b.action_label, b.action_url) == (("Call us", url) if url else (None, None))
    own = b.model_copy(update={"action_label": "Order online", "action_url": "https://example.com/order"})
    assert BrandBrief(**own.model_dump()).action_label == "Order online"  # the owner's own button stays
