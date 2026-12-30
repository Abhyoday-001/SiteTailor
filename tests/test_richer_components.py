"""Derived tint, alternating backgrounds, service items with icons."""
import re

import pytest
from test_site_builder import BRIEF, SPEC

from sitetailor.assets.ui_primitives import menu
from sitetailor.graph.nodes.assembler import TEMPLATE, index_astro, tokens_to_theme
from sitetailor.graph.nodes.design_director import render_preview
from sitetailor.schemas.design_spec import (
    ICONS,
    DesignSpec,
    Palette,
    answer_schema,
    contrast,
    design_problems,
    repair,
    tint,
)

ITEMS = [{"title": "Eggless cakes", "detail": "Made to order for birthdays and weddings.", "icon": "cake"},
         {"title": "Khari", "detail": "Crisp layers, baked every morning in our kitchen.", "icon": "croissant"},
         {"title": "Sourdough", "detail": "Long-proved loaves with a proper crust.", "icon": "wheat"}]


def _spec(items=ITEMS, **update):
    d = {**SPEC.model_dump(), **update}
    for s in d["sections"]:
        if s["kind"].startswith("services"):
            s["items"] = items
    return DesignSpec(**d)


@pytest.mark.parametrize("surface,ink,primary", [("#FDFBF7", "#2C241F", "#8C4A12"), ("#0D0D0D", "#F2F2F2", "#FF4500"),
                                                 ("#FFFFFF", "#767676", "#767676")])
def test_tint_keeps_text_readable(surface, ink, primary):
    t = tint(Palette(surface=surface, ink=ink, primary=primary, accent="#8B5A2B", muted="#7A6A5C"))
    assert re.fullmatch(r"#[0-9A-F]{6}", t)
    assert contrast(ink, t) >= 4.5 and contrast(primary, t) >= 3


def test_tint_is_visible_on_a_normal_palette_and_in_the_theme():
    t = tint(SPEC.style.palette)
    assert t != SPEC.style.palette.surface.upper() and f"--color-tint: {t};" in tokens_to_theme(SPEC.style)


@pytest.mark.parametrize("hero,tinted", [("brand", ["ServicesGrid"]), ("tint", ["ServicesGrid"]), ("plain", ["About"])])
def test_section_backgrounds_alternate_after_the_hero(hero, tinted):
    page = index_astro(_spec(hero_background=hero))
    assert re.findall(r"<(\w+)[^\n]* tinted />", page) == tinted
    assert f'background="{hero}"' in page


def test_split_hero_gets_the_service_icons():
    d = SPEC.model_dump()
    d["sections"][0]["kind"] = "hero-split"
    assert 'icons={["cake", "croissant", "wheat"]}' in index_astro(_spec(**d))


def test_items_need_a_sentence_and_a_known_icon():
    assert not [p for p in design_problems(_spec(), BRIEF) if "items" in p]
    bare = [{"title": "Cakes", "detail": "", "icon": "cake"}] * 3
    assert any("one sentence" in p for p in design_problems(_spec(bare), BRIEF))
    with pytest.raises(ValueError, match="icon"):
        _spec([{**ITEMS[0], "icon": "made-up"}] * 3)


def test_services_the_brief_does_not_name_are_dropped():
    brief = BRIEF.model_copy(update={"business_summary": "Bakery making eggless  cakes, khari and fresh sourdough."})
    items = [{**i, "source": q} for i, q in zip(ITEMS, ("Eggless cakes", "khari", "fresh sourdough"), strict=True)]
    invented = {"title": "Baking classes", "detail": "Learn to bake with our family.", "icon": "users", "source": "baking classes"}
    d = _spec([*items, invented]).model_dump()
    d["sections"][0]["items"] = items  # the model sometimes hangs the services on the hero
    d["sections"][2]["body"] = "Everything is eggless and baked in our own kitchen."
    fixed = repair(DesignSpec(**d), brief)
    assert [i.title for i in fixed.sections[2].items] == ["Eggless cakes", "Khari", "Sourdough"] and not fixed.sections[0].items
    assert design_problems(fixed, brief) == [] and "source" not in index_astro(fixed)
    del d["sections"][2]
    assert any("services-list section is required" in p for p in design_problems(repair(DesignSpec(**d), brief), brief))


def test_answer_schema_only_allows_quotes_from_the_brief_and_real_fonts():
    brief = BRIEF.model_copy(update={"business_summary": "Dental clinic: check-ups, cleaning and teeth whitening."})
    schema = answer_schema(brief)
    quotes = schema["$defs"]["Item"]["properties"]["source"]["enum"]
    assert {"check-ups", "cleaning", "teeth whitening"} <= set(quotes) and "and" not in quotes
    assert all(q in brief.business_summary for q in quotes)
    kinds = {next(iter(v["properties"]["kind"]["enum"])): v for v in schema["properties"]["sections"]["items"]["anyOf"]}
    assert kinds["services-list"]["properties"]["items"]["minItems"] == 2 and "items" not in kinds["hero-split"]["properties"]
    assert "Satoshi" not in schema["$defs"]["Typography"]["properties"]["body"]["enum"]
    assert "enum" not in DesignSpec.model_json_schema()["$defs"]["Item"]["properties"]["source"]  # not shared state


def test_type_scale_is_clamped_not_rejected():
    d = SPEC.model_dump()
    d["style"]["typography"]["scale_ratio"] = 1
    assert DesignSpec(**d).style.typography.scale_ratio == 1.1


def test_invented_numbers_in_item_details_are_caught():
    items = [{**ITEMS[0], "detail": "Two tiers from Rs 1450 with fresh cream."}, *ITEMS[1:]]
    assert any("1450" in p for p in design_problems(_spec(items), BRIEF))


def test_model_must_answer_the_new_fields_but_old_specs_still_load():
    schema = DesignSpec.model_json_schema()
    assert "hero_background" in schema["required"] and {"source", "title", "detail", "icon"} <= set(schema["$defs"]["Item"]["required"])
    old = SPEC.model_dump(exclude={"hero_background"})
    old["sections"][2]["items"] = ["Cakes", "Khari"]
    assert DesignSpec(**old).sections[2].items[0].title == "Cakes"


def test_every_icon_is_in_the_template_and_the_menu():
    source = (TEMPLATE / "src/components/Icon.astro").read_text(encoding="utf-8")
    assert set(re.findall(r'"([a-z0-9-]+)":', source)) == set(ICONS)
    assert all(i in menu(BRIEF) for i in ICONS)


def test_preview_shows_item_text_escaped():
    page = render_preview(BRIEF, _spec([{**ITEMS[0], "title": "<b>Cakes"}, *ITEMS[1:]]))
    assert "&lt;b&gt;Cakes" in page and "Crisp layers" in page and "tint" in page


def test_only_one_strong_block_and_menu_links_match_the_sections():
    brand, tinted = index_astro(_spec(hero_background="brand")), index_astro(_spec(hero_background="tint"))
    assert not re.search(r"<Contact[^\n]* dark />", brand) and re.search(r"<Contact[^\n]* dark />", tinted)
    sections = re.search(r"sections=\{(\[.*?\])\}", brand)[1]
    assert "services" in sections and "contact" not in sections and "hero" not in sections


def test_highlights_quote_the_brief_and_never_repeat_a_service():
    brief = BRIEF.model_copy(update={"business_summary": "Family-run bakery making eggless cakes, khari and sourdough in small batches."})
    good = [{"source": "Family-run", "title": "Run by a family", "detail": "The same family bakes for you.", "icon": "users"},
            {"source": "small batches", "title": "Never frozen", "detail": "Safe for you and your pets.", "icon": "clock"}]
    repeat = {"source": "khari", "title": "Khari", "detail": "Crisp layers from the oven.", "icon": "wheat"}
    invented = {"source": "award-winning", "title": "Awards", "detail": "We won many big awards.", "icon": "star"}

    def highlights(items):
        d = _spec([{**i, "source": q} for i, q in zip(ITEMS, ("eggless cakes", "khari", "sourdough"), strict=True)]).model_dump()
        d["sections"].insert(1, {"kind": "highlights", "headline": "The best in India", "body": "Award-winning.", "items": items})
        return [[s.headline + s.body, *(i.title + i.detail for i in s.items)] for s in repair(DesignSpec(**d), brief).sections if s.kind == "highlights"]
    assert highlights([*good, repeat, invented]) == [["Why choose us", "Family-run", "Small batches"]]  # no claim survives
    assert highlights([{"source": g["source"], "icon": g["icon"]} for g in good])  # what the narrowed schema lets the model answer
    assert highlights([good[0], good[0], repeat, invented]) == []  # too little left: the optional section goes
