"""Client changes: the model only chooses, code carries out. No model here: its answers are written by hand."""
import json
import re
import shutil
import struct
import zlib
from typing import get_args

import pytest
from test_audits import needs_node
from test_site_builder import BRIEF, SPEC

from sitetailor.benchmarks.instructions import look
from sitetailor.graph.nodes.assembler import TEMPLATE, assemble, build_site
from sitetailor.graph.nodes.audit import audit
from sitetailor.graph.nodes.changes import (
    ICON,
    INDEX,
    THEME,
    Page,
    answer_schema,
    customise,
    get,
    put,
)
from sitetailor.graph.nodes.code_builder import EditError
from sitetailor.schemas.change import FEATURES, LOOKS
from sitetailor.schemas.design_spec import DesignSpec, contrast


def _site(tmp_path):
    return assemble(BRIEF, SPEC, tmp_path / "site")


def _ask(site, request, *changes):
    """Answers in order; the last one repeats."""
    answers = [c if isinstance(c, list) else [c] for c in changes]
    def generate(prompt, system="", schema=None):
        if "kinds" in schema["properties"]:
            return json.dumps({"kinds": [c["do"] for c in answers[0]][:3]})
        if "changes" not in schema["properties"]:
            return "{}"  # asked for code edits: this model cannot
        return json.dumps({"changes": answers.pop(0) if len(answers) > 1 else answers[0]})
    return customise(generate, request, site)


def test_props_are_read_and_written_as_json():
    line = '  <Contact headline={"Say \\"hi\\" {now} />"} body={"b"} background="plain" dark />'
    assert get(line, "headline") == 'Say "hi" {now} />' and get(line, "background") == "plain" and get(line, "dark") is True and get(line, "x") is None
    line = put(put(put(line, "dark", None), "headline", "Ünï"), "names", True)
    assert line == '  <Contact headline={"Ünï"} body={"b"} background="plain" names />'


def test_words_move_remove_and_steps_change_only_what_was_asked(tmp_path):
    site = _site(tmp_path)
    before = (site / INDEX).read_text(encoding="utf-8")
    old, done = _ask(site, 'The heading of the services should be "Our cakes"', {"do": "change words", "text": "services.headline", "new": "Our cakes"})
    assert old == {INDEX: before} and done == 'services.headline now says "Our cakes"'
    assert (site / INDEX).read_text(encoding="utf-8") == before.replace("What we bake", "Our cakes")
    _ask(site, "Services first, no about. Then steps: Order, Bake. Call it How it works", [
        {"do": "move section", "section": "services", "place": "directly after", "other": "hero"}, {"do": "remove section", "section": "about"},
        {"do": "add section with numbered steps", "headline": "How it works", "steps": [{"title": "Order"}, {"title": "Bake"}], "place": "directly after", "other": "services"}])
    page = Page((site / INDEX).read_text(encoding="utf-8"))
    assert page.keys() == ["hero", "services", "steps", "contact", "footer"]
    text = "\n".join(page.lines)
    assert "import Steps" in text and "import About" not in text and 'sections={["services"]}' in text


def test_what_is_not_there_or_not_said_is_refused(tmp_path):
    site = _site(tmp_path)
    before = (site / INDEX).read_text(encoding="utf-8")
    for change in ({"do": "change words", "text": "about.text", "new": "Award-winning bakers since 1950."}, {"do": "remove section", "section": "contact"},
                   {"do": "move section", "section": "services", "place": "directly after", "other": "about"},  # it is there already
                   {"do": "switch feature", "feature": "gallery photo opens large on click", "on": True}):
        with pytest.raises(ValueError):
            _ask(site, "Make the about text nicer", change)
    assert (site / INDEX).read_text(encoding="utf-8") == before
    # a rejected answer is asked again, with the reason
    _, done = _ask(site, "Say more", {"do": "remove section", "section": "gallery"}, {"do": "change look", "section": "about", "look": "larger text"})
    assert done == "about: larger text"
    schema = answer_schema(Page(before), [])
    assert schema["$defs"]["Look"]["properties"]["section"]["enum"] == ["hero", "about", "services", "contact"]
    assert "#/$defs/AboutPhoto" not in json.dumps(schema["properties"])  # the owner gave no photo


def test_the_model_is_asked_for_the_kind_first_and_the_contact_section_cannot_be_talked_away(tmp_path):
    site, seen = _site(tmp_path), []
    def generate(prompt, system="", schema=None):
        seen.append((prompt, schema))
        return json.dumps({"kinds": ["remove section"]} if "kinds" in schema["properties"] else {"changes": [{"do": "remove section", "section": "contact"}]})
    with pytest.raises(EditError, match="has to stay"):
        customise(generate, "Take the contact part out", site)
    assert len(seen) == 2 and "about: the About text" in seen[0][0]  # refused at once: no retry, no code edit
    assert [x["$ref"] for x in seen[1][1]["properties"]["changes"]["items"]["anyOf"]] == ["#/$defs/Remove", "#/$defs/Other"]


def test_the_model_sees_the_options_and_an_answer_without_effect_is_asked_again(tmp_path):
    site, prompts = _site(tmp_path), []
    answers = [[{"do": "change look", "section": "about", "look": x} for x in ("dark background", "light background")],
               [{"do": "switch feature", "feature": "menu bar stays visible while scrolling", "on": False}], [{"do": "change look", "section": "about", "look": "larger text"}]]
    def generate(prompt, system="", schema=None):
        if "kinds" in schema["properties"]:
            return '{"kinds": ["change look", "switch feature"]}'
        prompts.append(prompt)
        return json.dumps({"changes": answers.pop(0)})
    assert customise(generate, "The About text is too small", site)[1] == "about: larger text"
    assert all(f"- {x}\n" in prompts[0] for x in (*get_args(LOOKS), *get_args(FEATURES)))
    assert "two changes of the same thing" in prompts[1] and "already has this" in prompts[2]


def test_the_owners_capitals_win(tmp_path):
    site = _site(tmp_path)
    _ask(site, 'Rename "Fresh sourdough" to "Slow sourdough"', {"do": "change words", "text": "services.3.title", "new": "Slow Sourdough"})
    assert '"title": "Slow sourdough"' in (site / INDEX).read_text(encoding="utf-8")


def test_looks_add_up_and_survive_the_next_change(tmp_path):
    site = _site(tmp_path)
    for x in ("larger heading", "larger heading", "dark background"):
        _ask(site, "x", {"do": "change look", "section": "about", "look": x})
    assert json.loads((site / "src/looks.json").read_text()) == {"about": {"heading": 2, "scheme": "dark"}}
    css = (site / "src/styles/looks.css").read_text()
    assert "#about { --color-surface: #2C241F; --color-ink: #FDFBF7; --color-primary: #FDFBF7;" in css and "--text-3xl: 3.8147rem" in css


def test_the_main_colour_changes_everywhere_and_stays_readable(tmp_path):
    site = _site(tmp_path)
    _ask(site, "x", {"do": "change look", "section": "about", "look": "dark background"})
    read = lambda p: (site / p).read_text(encoding="utf-8")
    before = {p: read(p) for p in (THEME, ICON, INDEX)}
    old, done = _ask(site, "Make it sandstone brown #8B4513", {"do": "change the main colour", "colour": "#a0522d"})  # the owner's code wins
    assert done == "the main colour is now #8B4513" and set(old) == {THEME, ICON} and old[THEME] == before[THEME]
    assert "--color-primary: #8B4513;" in read(THEME) and 'fill="#8B4513"' in read(ICON) and read(INDEX) == before[INDEX]
    _, done = _ask(site, "Make it yellow", [{"do": "change the main colour", "colour": x} for x in ("#FFEE00", "#FFEE00", "#CCBB00")])
    v = dict(re.findall(r"--color-([\w-]+): (#\w+);", read(THEME)))
    assert "hard to read" in done and min(contrast(v["primary"], v["surface"]), contrast(v["primary"], v["tint"]), contrast(v["button-dark"], v["button-dark-text"])) >= 4.5
    with pytest.raises(EditError):
        _ask(site, "Make it yellow", {"do": "change the main colour", "colour": v["primary"]})


def _png(path, shade):
    """A plain 1600x1000 picture, without an image library."""
    row = b"\0" + bytes([shade, shade, shade]) * 1600
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1600, 1000, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(row * 1000)) + chunk(b"IEND", b""))
    return str(path)


@needs_node
def test_every_part_switched_on_passes_the_audit(tmp_path):
    photos = [_png(tmp_path / f"{n}.png", 250) for n in ("shop-front", "honey-tart", "shop-counter", "old-oven", "family-at-work")]  # near white: the hard case for text on it
    sections = [s.model_dump() for s in SPEC.sections]
    sections[0]["kind"] = "hero-centered"
    sections[3:3] = [{"kind": "gallery", "headline": "From our oven", "body": ""}]
    site = assemble(BRIEF.model_copy(update={"media_paths": photos}), DesignSpec(**SPEC.model_dump() | {"sections": sections}), tmp_path / "site")
    on = [{"do": "switch feature", "feature": f, "on": True} for f in get_args(FEATURES)]
    _ask(site, "everything", on)
    looks = [{"do": "change look", "section": s, "look": x} for s, x in (("about", "dark background"), ("services", "brand colour background"), ("contact", "light background"),
             ("gallery", "3 columns"), ("services", "more space between the items"), ("about", "larger text"))]
    _ask(site, "looks", looks)
    _ask(site, "our cakes, order, bake, photos", [{"do": "add second button at the top", "label": "Our cakes", "goes_to": "services"}, {"do": "photo beside the About text", "photo": "honey-tart.png"},
         {"do": "add section with numbered steps", "headline": "Order", "steps": [{"title": "Order"}, {"title": "Bake"}], "place": "directly after", "other": "services"}])
    shutil.copytree(TEMPLATE / "node_modules", site / "node_modules", symlinks=True)
    ok, log = build_site(site)
    assert ok, log
    report, _ = audit(site, tmp_path / "audit", gates={"seo": False, "npm_audit": False})
    assert report.passed, report.issues()
    page = look(site / "dist")
    assert page["opens"] and page["stuck"] and page["phone"]["s"]["gallery"]["strip"] and not page["phone"]["overflow"]
    assert page["s"]["about"]["light"] < 0.35 and page["s"]["about"]["photos"] and page["s"]["gallery"]["columns"] == 3
    assert page["order"] == ["hero", "about", "services", "steps", "gallery", "contact"] and page["s"]["hero"]["y"] == 0
