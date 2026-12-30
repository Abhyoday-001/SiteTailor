"""Pages of different trades are put together differently, each with a drawing of its trade."""
import re
import shutil

import pytest
from test_audits import needs_node
from test_site_builder import BRIEF, SPEC

from sitetailor.assets.ui_primitives import menu
from sitetailor.graph.nodes.assembler import (
    TEMPLATE,
    assemble,
    build_site,
    index_astro,
)
from sitetailor.graph.nodes.audit import audit
from sitetailor.schemas.brand_brief import BrandBrief
from sitetailor.schemas.design_spec import (
    ARTWORKS,
    COMPOSITIONS,
    DesignSpec,
    Item,
    compose,
    fitting_art,
    repair,
)

ITEMS = [Item(title=t, detail="", icon="star") for t in ("Custom eggless cakes", "Nankhatai and khari", "Fresh sourdough")]


def _spec(art):
    sections = [s.model_copy(update={"items": ITEMS}) if s.kind == "services-grid" else s for s in SPEC.sections]
    return DesignSpec(**{**SPEC.model_dump(), "artwork": art, "sections": [s.model_dump() for s in sections]})


def test_every_artwork_is_drawn_composed_and_offered():
    drawn = {p.stem for p in (TEMPLATE / "src/components/art").glob("*.astro")}
    assert drawn == set(ARTWORKS) == set(COMPOSITIONS) and all(a in menu(BRIEF) for a in ARTWORKS)


def test_trades_get_different_pages_and_lose_nothing():
    shapes = {a: tuple(s.kind for s in compose(_spec(a)).sections) for a in ARTWORKS}
    assert max(map(list(shapes.values()).count, shapes.values())) <= 3  # even a page with only about and services
    for a, kinds in shapes.items():
        assert kinds[0].startswith("hero") and kinds[-2:] == ("contact", "footer") and len(kinds) == len(SPEC.sections), a
    assert compose(_spec("none")) == _spec("none")
    assert {compose(_spec(a), photo=True).sections[0].kind for a in ARTWORKS} == {"hero-centered"}  # text over the owner's photo


def test_no_layout_is_the_default():
    """Trades may share a hero or a services layout, but no two share the whole page and no layout takes over."""
    services = [c[2] for c in COMPOSITIONS.values()]
    assert len({(h, s, o) for h, _, s, o in COMPOSITIONS.values()}) == len(COMPOSITIONS)
    assert max(map(services.count, services)) <= 7
    wide = {p.stem for p in (TEMPLATE / "src/components/art").glob("*.astro") if 'viewBox="0 0 1200' in p.read_text(encoding="utf-8")}
    assert {a for a, c in COMPOSITIONS.items() if c[0] == "hero-centered"} == wide | {"temple"}


def test_only_the_first_proposal_is_composed():
    """add=False: the owner has seen the page, so their changes at the gate keep the order they asked for."""
    def order(spec):
        return [s.kind.split("-")[0] for s in spec.sections]
    assert order(repair(_spec("barbell"), BRIEF, add=False)) == ["hero", "about", "services", "contact", "footer"]
    assert order(repair(_spec("barbell"), BRIEF)) == ["hero", "services", "about", "contact", "footer"]


def test_the_brief_settles_drawing_icons_and_repeated_cards():
    from sitetailor.schemas.design_spec import Item
    b = BRIEF.model_copy(update={"business_summary": "Tailoring shop for custom shirts, suits, blouses and alterations. Plumbing and carpentry repairs."})
    d = _spec("loom")
    def cards(*pairs):
        items = [Item(source=s, title=t, detail="", icon="spool") for s, t in pairs]
        done = repair(d.model_copy(update={"sections": [s.model_copy(update={"items": items}) if s.kind.startswith("services") else s for s in d.sections]}), b)
        return done.artwork, [(i.title, i.icon) for s in done.sections if s.kind.startswith("services") for i in s.items]
    assert cards(("Plumbing", "Repairs"), ("carpentry", "Repairs")) == ("sewing", [("Plumbing repairs", "droplets"), ("Carpentry repairs", "hammer")])
    wide = "shop for custom shirts, suits, blouses and alterations"
    assert cards((wide, "Custom shirts"), (wide, "Alterations"))[1] == [("Custom shirts", "shirt"), ("Alterations", "scissors")]
    b = b.model_copy(update={"business_summary": "Temple design and construction. Mountain temples and hand carving."})
    assert cards(("Temple design and construction", "Temple design and construction"), ("Mountain temples", "Mountain temples"), ("hand carving", "Hand carving"))[1] == [
        ("Temple design and construction", "landmark"), ("Mountain temples", "mountain"), ("Hand carving", "hammer")]


@pytest.mark.parametrize(("summary", "art"), [
    ("Bicycle shop. We sell new bicycles and repair them.", "bicycle"), ("Motorbike and scooter rentals by the day.", "scooter"),
    ("Car repair and car wash.", "car"), ("Carpentry and electrical work with care.", "tools"), ("Hair salon for haircuts and beauty care.", "salon"),
    ("Handmade furniture, sofas and beds.", "furniture"), ("Goldsmith making jewellery.", "jewellery"), ("Family doctor and pharmacy.", "clinic"),
    ("Dental clinic for the whole family.", "tooth"), ("Construction company, we build houses.", "house"), ("Guest house with six rooms.", "haveli"),
    ("Guitar, tabla and singing classes.", "music")])
def test_the_brief_names_the_trade(summary, art):
    """Whatever the model picked."""
    brief = BRIEF.model_copy(update={"business_summary": summary})
    assert {fitting_art(_spec(a), brief).artwork for a in ("spine", art)} == {art}


def test_a_first_proposal_without_about_gets_the_owners_words():
    bare = _spec("ledger").model_copy(update={"sections": [s for s in _spec("ledger").sections if s.kind != "about"]})
    brief = BRIEF.model_copy(update={"business_summary": "Tax filing, audits and bookkeeping for small businesses and individuals."})
    assert [s.body for s in repair(bare, brief).sections if s.kind == "about"] == [brief.business_summary]
    assert not [s for s in repair(bare, brief, add=False).sections if s.kind == "about"]


def test_drawing_stands_in_the_hero_or_beside_the_text_when_there_is_a_photo():
    page = index_astro(compose(_spec("bakery")))
    assert re.search(r'<HeroCentered [^\n]*art={"bakery"}', page) and not re.search(r'<About [^\n]*art=', page)
    page = index_astro(compose(_spec("bakery")), photo=True)
    assert re.search(r'<About [^\n]*art={"bakery"}', page) and not re.search(r'<Hero\w+ [^\n]*art=', page)


@needs_node
@pytest.mark.parametrize("art", ["barbell", "bakery", "camera", "ledger", "scales", "haveli", "bicycle", "music"])
def test_each_composition_builds_and_passes_every_gate(tmp_path, art):
    site = assemble(BRIEF, compose(_spec(art)), tmp_path / "site")
    shutil.copytree(TEMPLATE / "node_modules", site / "node_modules", symlinks=True)
    ok, log = build_site(site)
    assert ok, log[-2000:]
    assert 'class="art' in (site / "dist/index.html").read_text(encoding="utf-8")
    report, _ = audit(site, tmp_path / "shots")
    assert report.passed, report.issues()


def test_no_icon_twice_in_a_section_and_first_proposals_avoid_the_usual_fonts():
    from sitetailor.schemas.design_spec import Item, answer_schema, distinct_icons

    icons = [i.icon for i in distinct_icons([Item(title=t, icon="spool") for t in ("Sarees", "Weaves", "Stoles", "Shawls", "Dupattas", "Yarn")])]
    assert icons[0] == "spool" and len(set(icons)) == 6
    b = BrandBrief(company_name="Kesar", business_summary="A bakery making cakes and bread.", location="Pune", theme="warm")
    def fonts(role, **kw):
        return answer_schema(b, **kw)["$defs"]["Typography"]["properties"][role]["enum"]
    assert not {"Space Grotesk", "Space Mono"} & set(fonts("heading", first=True)) and "DM Serif Display" not in fonts("body", first=True)
    assert "Space Grotesk" in fonts("heading")  # the owner may ask for it
