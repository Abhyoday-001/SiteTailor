"""The register: every job of the owner's in one table, as written, with a search that needs no server."""
import shutil

import pytest
from playwright.sync_api import sync_playwright
from test_changes import _ask
from test_site_builder import BRIEF, SPEC

from sitetailor.graph.nodes.assembler import TEMPLATE, assemble, build_site
from sitetailor.graph.nodes.audit import audit
from sitetailor.graph.nodes.changes import INDEX
from sitetailor.graph.nodes.design_director import _prompt
from sitetailor.schemas.brand_brief import BrandBrief, register_table
from sitetailor.schemas.translation import page_copy
from sitetailor.tools.browser import launch, serve

TOWNS = ("Siddhpur", "Dwarka", "Surat, Adajan", "\u0ab8\u0ac1\u0ab0\u0aa4")


def _rows(n):
    return "Name\tPlace\tYear\n" + "".join(f"Temple {k} <b>\t{TOWNS[k % 4]}\t{1980 + k % 45}\n" for k in range(1, n + 1))


def _brief(n, **more):
    return BrandBrief(**{**BRIEF.model_dump(), "register_of_work": register_table(_rows(n)), **more})


def test_a_table_is_read_the_way_people_keep_it():
    pasted = "\ufeff\n  Works since 1985\t\t\t\n\t\t\t\nName\tPlace\t\tYear\n\"Jain temple,\n  main hall\"\tSiddhpur\t\t2019\n12\" slab\tSurat\n".lstrip("\ufeff")
    table = register_table(pasted)
    assert table.columns == ["Name", "Place", "Year"] and table.rows == [["Jain temple, main hall", "Siddhpur", "2019"], ['12" slab', "Surat", ""]]
    assert register_table('Name,Place\n"Shah, Mehta & Co",Surat').rows == [["Shah, Mehta & Co", "Surat"]] and register_table(" \n") is None
    for wrong, why in (("Name\t\nA\tB", "column 2"), ("Name\nA\n" * 501, "1000"), (f"Name\n{'x' * 301}", "300"), ("Name\tPlace", "headings")):
        with pytest.raises(ValueError, match=why):
            register_table(wrong)


def test_the_model_sees_none_of_it_and_the_client_can_remove_it(tmp_path):
    brief = _brief(20)
    assert "Siddhpur" not in _prompt(brief, None, None)
    assert {k: v for k, v in page_copy(brief, SPEC).items() if k.startswith("column.")} == {"column.1": "Name", "column.2": "Place", "column.3": "Year"}
    site = assemble(brief, SPEC, tmp_path / "site")
    _ask(site, "Remove the list of all our work", {"do": "remove section", "section": "register"})
    assert "Register" not in (site / INDEX).read_text(encoding="utf-8")


@pytest.mark.skipif(not (TEMPLATE / "node_modules").exists(), reason="template node_modules missing")
def test_a_visitor_searches_four_hundred_rows(tmp_path):
    brief = _brief(400, languages=["en", "gu"])
    word = "\u0a86 \u0aae\u0abe\u0aa4\u0acd\u0ab0 \u0a9a\u0a95\u0abe\u0ab8\u0ab5\u0abe \u0aae\u0abe\u0a9f\u0ac7"
    site = assemble(brief, SPEC, tmp_path / "site", translations={"gu": {k: word for k in page_copy(brief, SPEC)}})
    shutil.copytree(TEMPLATE / "node_modules", site / "node_modules", symlinks=True)
    ok, log = build_site(site)
    assert ok, log
    report, _ = audit(site, tmp_path / "shots", gates={"seo": False, "npm_audit": False, "security": False})
    assert report.passed, report.issues()
    assert {"all-work-mobile", "gu-all-work-desktop"} <= set(report.screenshots)
    with serve(site / "dist") as base, sync_playwright() as p:
        browser = launch(p)
        page = browser.new_page(viewport={"width": 375, "height": 800})
        page.goto(base)
        assert page.locator("#register tbody tr").count() == 6
        page.click("#register a")
        rows, count = page.locator("#register tbody tr:visible"), page.locator("#register [role=status]")
        assert page.url.endswith("/all-work/") and rows.count() == 50 and count.inner_text() == "400 / 400"
        assert page.evaluate("document.documentElement.scrollWidth") <= 375 and "<b>" in rows.first.inner_text()
        page.get_by_label("Search").fill("  DWARKA 1981 ")  # any order, any case, every word
        found = [r for r in brief.register_of_work.rows if r[1:] == ["Dwarka", "1981"]]
        assert rows.count() == len(found) > 0 and count.inner_text() == f"{len(found)} / 400"
        page.get_by_label("Search").fill(TOWNS[3])
        assert rows.count() == 100
        page.get_by_label("Search").fill("nowhere")
        assert rows.count() == 0 and count.inner_text() == "0 / 400"
        page.get_by_label("Search").fill("")
        page.get_by_role("button", name="See all").click()
        assert rows.count() == 400
        plain = browser.new_context(java_script_enabled=False).new_page()  # no script: everything is there, and no dead search box
        plain.goto(base + "all-work/")
        assert plain.locator("#register tbody tr:visible").count() == 400 and not plain.locator("#register input").is_visible()
        browser.close()
