"""Projects: the owner's finished work, each with a page of its own, in every language of the site."""
import json
import shutil

import pytest
from pydantic import ValidationError
from test_changes import _ask
from test_site_builder import BRIEF, SPEC

from sitetailor.graph.nodes.assembler import (
    TEMPLATE,
    assemble,
    build_site,
    projects,
)
from sitetailor.graph.nodes.audit import audit
from sitetailor.graph.nodes.changes import INDEX
from sitetailor.graph.nodes.translator import translate
from sitetailor.schemas.brand_brief import BrandBrief
from sitetailor.schemas.translation import page_copy
from sitetailor.tools import browser

PHOTO = "examples/media/model-rocket.jpg"
WORK = [{"name": "Wedding cake", "place": "Surat, 2021", "detail": "Four tiers.\n\nMade in two days.", "photos": [PHOTO, "examples/media/magnifying-glass-on-leaves.jpg"]},
        {"name": "Wedding cake!", "detail": "Another one."}, {"name": "\u0915\u0947\u0915", "photos": [PHOTO]}, {"name": "School fair"}]
BAKERY = BrandBrief(**BRIEF.model_dump(exclude={"projects", "languages"}), projects=WORK, languages=["en", "hi"])


def test_addresses_are_plain_and_different_and_an_empty_project_has_no_page():
    out = projects(BAKERY, {"hi": {"project.2.1": "X", "project.1.2": "Y"}})
    assert [p["slug"] for p in out] == ["wedding-cake", "wedding-cake-2", "project-3", "school-fair"]
    assert [p["page"] for p in out] == [True, True, True, False]
    assert out[1]["detail"] == {"en": ["Another one."], "hi": ["X"]} and out[0]["detail"]["hi"] == ["Four tiers.", "Y"] and out[0]["photos"] == ["_project-1-1.jpg", "_project-1-2.jpg"]
    with pytest.raises(ValidationError):
        BrandBrief(**BRIEF.model_dump(exclude={"projects"}), projects=[{"name": "n" * 3}] * 13)


def test_long_project_texts_are_translated_in_small_groups():
    asked = []

    def model(prompt, system, schema):
        asked.append(list(schema["properties"]))
        return json.dumps({k: "\u0928\u092e\u0938\u094d\u0924\u0947 Kesar Bakehouse" for k in schema["properties"]})
    many = BAKERY.model_copy(update={"projects": [p.model_copy(update={"detail": "Bread for a school."}) for p in BAKERY.projects] * 2})
    done = translate(model, many, SPEC, "hi")
    assert set(done) == set(page_copy(many, SPEC)) and [len(a) for a in asked[1:]] == [3, 3, 2]
    assert not any(k.startswith("project") for k in asked[0])


def test_two_moves_that_cancel_each_other_out_are_asked_again(tmp_path):
    site = assemble(BAKERY.model_copy(update={"languages": ["en"]}), SPEC, tmp_path / "site")
    there = {"do": "move section", "section": "projects", "place": "directly before", "other": "services"}
    back = {"do": "move section", "section": "services", "place": "directly before", "other": "projects"}
    _, done = _ask(site, "Show the projects before the services", [there, back], [there])
    page = (site / INDEX).read_text(encoding="utf-8")
    assert done == "projects moved directly before services" and page.index("<Projects") < page.index("<ServicesGrid")


def test_a_link_to_a_section_of_another_page_is_checked(tmp_path):
    (tmp_path / "b").mkdir()
    (tmp_path / "index.html").write_text('<!doctype html><title>t</title><a href="/b/#yes">a</a><a href="/b/#no">b</a>', encoding="utf-8")
    (tmp_path / "b/index.html").write_text('<p id="yes">x</p>', encoding="utf-8")
    assert browser.inspect(tmp_path, tmp_path / "shots")["broken_links"] == ["/b/#no: no element with this id"]


@pytest.mark.skipif(not (TEMPLATE / "node_modules").exists(), reason="template node_modules missing")
def test_every_project_has_a_page_that_passes_the_checks_and_leaves_with_its_section(tmp_path):
    hindi = {k: "\u092f\u0939 \u0915\u0947\u0935\u0932 \u091c\u093e\u0901\u091a \u0915\u0947 \u0932\u093f\u090f \u0939\u0948" for k in page_copy(BAKERY, SPEC)}
    site = assemble(BAKERY, SPEC, tmp_path / "site", translations={"hi": hindi})
    shutil.copytree(TEMPLATE / "node_modules", site / "node_modules", symlinks=True)
    ok, log = build_site(site)
    assert ok, log
    pages = lambda: sorted(p.parent.relative_to(site / "dist").as_posix() for p in (site / "dist").glob("**/projects/*/index.html"))
    assert pages() == [f"{up}projects/{s}" for up in ("hi/", "") for s in ("project-3", "wedding-cake", "wedding-cake-2")]
    text = (site / "dist/projects/wedding-cake/index.html").read_text(encoding="utf-8")
    assert "<title>Wedding cake | Kesar Bakehouse</title>" in text and "Surat, 2021" in text and "Made in two days." in text
    assert 'href="/hi/projects/wedding-cake/"' in text and 'href="/#contact"' in text
    assert "/projects/school-fair/" not in (site / "dist/index.html").read_text(encoding="utf-8")
    report, _ = audit(site, tmp_path / "shots", gates={"seo": False, "npm_audit": False, "security": False})
    assert report.passed, report.issues()
    assert {"projects-wedding-cake-mobile", "hi-projects-project-3-desktop"} <= set(report.screenshots)
    index = site / "src/pages/index.astro"
    index.write_text("\n".join(x for x in index.read_text(encoding="utf-8").splitlines() if "Projects" not in x), encoding="utf-8")
    assert build_site(site)[0] and pages() == []


def test_the_client_can_move_rename_and_remove_the_projects(tmp_path):
    site = assemble(BAKERY.model_copy(update={"languages": ["en"]}), SPEC, tmp_path / "site")
    _ask(site, 'Projects before the services, titled "Our cakes"', [
        {"do": "move section", "section": "projects", "place": "directly before", "other": "services"},
        {"do": "change words", "text": "projects.headline", "new": "Our cakes"}])
    page = (site / INDEX).read_text(encoding="utf-8")
    assert page.index("<Projects") < page.index("<ServicesGrid") and '<Projects headline={"Our cakes"}' in page
    assert page.index('"projects"') < page.index('"services"')  # the menu follows
    _ask(site, "Take the projects away", {"do": "remove section", "section": "projects"})
    assert "rojects" not in (site / INDEX).read_text(encoding="utf-8")
