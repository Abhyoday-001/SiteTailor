"""Menu, catalogue or price list: the owner's items and prices, exactly as written."""
import json
import shutil

import pytest
from pydantic import ValidationError
from test_changes import _ask
from test_site_builder import BRIEF, SPEC

from sitetailor.graph.nodes.assembler import TEMPLATE, assemble, build_site
from sitetailor.graph.nodes.audit import audit
from sitetailor.graph.nodes.changes import INDEX, _new_price
from sitetailor.graph.nodes.code_builder import EditError
from sitetailor.graph.nodes.design_director import _prompt
from sitetailor.graph.nodes.translator import translate
from sitetailor.schemas.brand_brief import BrandBrief, list_items
from sitetailor.schemas.translation import page_copy

PHOTOS = ["examples/media/model-rocket.jpg", "examples/media/magnifying-glass-on-leaves.jpg"]
CAKES = [{"name": "Chocolate cake", "price": "₹1,450 a kg", "detail": "Dark, not sweet", "photo": PHOTOS[0]}, {"name": "Plum tart", "price": "on request", "photo": PHOTOS[1]}]
BREAD = [{"name": f"Loaf {'abcdefghijklmnop'[n]}", "price": f"₹{60 + n}"} for n in range(16)] + [{"name": "Plum tart", "price": "₹35"}]


def _brief(*groups, **more):
    return BrandBrief(**BRIEF.model_dump(exclude={"catalogue", *more}), catalogue=[{"name": n, "items": i} for n, i in groups], **more)


def _list(site):
    return {i["name"]["en"]: i["price"] for g in json.loads((site / "src/site.json").read_text(encoding="utf-8"))["catalogue"]["groups"] for i in g["items"]}


def test_lines_become_items_and_the_model_sees_no_prices():
    assert list_items("Khari | ₹80 | Crisp | salted\n | \nBun\t₹10") == [{"name": "Khari", "price": "₹80", "detail": "Crisp | salted"}, {"name": "Bun", "price": "₹10"}]
    assert "1,450" not in _prompt(_brief(("Cakes", CAKES)), None, None)
    with pytest.raises(ValidationError, match="150"):
        _brief(*[(f"G{n}", [{"name": "Bun"}] * 60) for n in range(3)])
    with pytest.raises(ValidationError, match="name"):
        _brief(("", CAKES), ("Bread", BREAD))


def test_names_are_translated_in_groups_of_twenty_and_prices_not_at_all():
    asked = []

    def model(prompt, system, schema):
        asked.append(len(schema["properties"]))
        assert "₹" not in prompt
        return json.dumps({k: "नमस्ते Kesar Bakehouse" for k in schema["properties"]})
    brief = _brief(("Cakes", CAKES), ("Bread", BREAD), languages=["en", "hi"])
    assert set(translate(model, brief, SPEC, "hi")) == set(page_copy(brief, SPEC)) and asked[1:] == [20, 2]


def test_a_price_can_change_and_an_item_can_go(tmp_path):
    site = assemble(_brief(("Cakes", CAKES), ("Bread", BREAD)), SPEC, tmp_path / "site")
    before = (site / "src/site.json").read_text(encoding="utf-8")
    old, done = _ask(site, "Loaf a costs 75 from now on", {"do": "change a price", "item": "Loaf a", "price": "75"})
    assert old == {"src/site.json": before} and done == "Loaf a now costs ₹75 (it was ₹60)" and _list(site)["Loaf a"] == "₹75"
    for wrong in ({"do": "change a price", "item": "Loaf a", "price": "₹85"}, {"do": "change a price", "item": "Loaf a", "price": "₹80 only today"},
                  {"do": "change a price", "item": "Croissant", "price": "₹80"}, {"do": "change a price", "item": "Loaf a", "price": "₹75"},
                  {"do": "change a price", "item": "Loaf a", "price": "₹75 to ₹80"}):  # a real answer, Dec 29
        with pytest.raises((EditError, ValueError)):
            _ask(site, "Loaf a is 80", wrong)
    _ask(site, "No more plum tart in the bread", {"do": "take an item off the list", "item": "Bread: Plum tart"})
    assert _list(site)["Plum tart"] == "on request" and len(_list(site)) == 18  # the one under Cakes stays
    assert [_new_price(*x) for x in (("1,500", "₹1,450 a kg"), ("₹90", "₹80"), ("90", "₹80, two for ₹150"), ("₹1,900", "from ₹1,800"), ("₹90 each", "₹80"))] == [
        "₹1,500 a kg", "₹90", "90", "from ₹1,900", "₹90 each"]


@pytest.mark.skipif(not (TEMPLATE / "node_modules").exists(), reason="template node_modules missing")
def test_a_long_list_has_its_own_page_and_a_short_one_does_not(tmp_path):
    brief = _brief(("Cakes", CAKES), ("Bread", BREAD), ("More", [{"name": "Candles"}]), languages=["en", "hi"])
    site = assemble(brief, SPEC, tmp_path / "site", translations={"hi": {k: "यह केवल जाँच के लिए है" for k in page_copy(brief, SPEC)}})
    shutil.copytree(TEMPLATE / "node_modules", site / "node_modules", symlinks=True)
    ok, log = build_site(site)
    assert ok, log
    home, full, hindi = ((site / "dist" / p / "index.html").read_text(encoding="utf-8") for p in ("", "menu", "hi/menu"))
    assert 'href="/menu/"' in home and "₹60" in home and "₹74" not in home and "₹74" in full and "₹1,450 a kg" in hindi
    assert 'href="/hi/menu/"' in full and "<title>Menu | Kesar Bakehouse</title>" in full
    report, _ = audit(site, tmp_path / "shots", gates={"seo": False, "npm_audit": False, "security": False})
    assert report.passed, report.issues()
    assert {"menu-mobile", "hi-menu-desktop"} <= set(report.screenshots)
    facts = json.loads((site / "src/site.json").read_text(encoding="utf-8"))
    facts["catalogue"]["groups"].pop(1)
    (site / "src/site.json").write_text(json.dumps(facts), encoding="utf-8")
    assert build_site(site)[0] and not (site / "dist/menu").exists() and 'href="/menu/"' not in (site / "dist/index.html").read_text(encoding="utf-8")
    assert "<Catalogue" in (site / INDEX).read_text(encoding="utf-8")
