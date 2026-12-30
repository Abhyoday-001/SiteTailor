"""Other languages. Translated copy is checked in code before a human sees it, then gets its own page."""
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from sitetailor.graph.nodes.assembler import (
    ANCHORS,
    assemble,
    index_astro,
    tokens_to_theme,
)
from sitetailor.graph.nodes.design_director import DesignError, make_node
from sitetailor.graph.nodes.supervisor import editable
from sitetailor.graph.nodes.translator import translate
from sitetailor.schemas.brand_brief import BrandBrief
from sitetailor.schemas.design_spec import DesignSpec, google_fonts, repair
from sitetailor.schemas.translation import (
    LANGUAGES,
    english_left,
    numbers,
    page_copy,
    script_share,
    translated,
    translation_problems,
)

NAME = "Kesar Bakehouse"
BRIEF = BrandBrief(company_name=NAME, business_summary="Family bakery making eggless cakes and khari.",
                   location="Navrangpura, Ahmedabad", theme="warm", contact_details="Open 8-8",
                   testimonials=["Best khari in town. - Meera"], languages=["gu", "en", "hi"])
SPEC = DesignSpec(rationale="Warm colours suit a family bakery in Navrangpura.", style={
    "palette": {"surface": "#FFF8F0", "ink": "#2B1D14", "primary": "#8C4A12", "accent": "#D9822B", "muted": "#7A6A5C"},
    "typography": {"heading": "Fraunces", "body": "Source Sans 3", "scale_ratio": 1.25}, "radius_px": 8, "spacing_unit_px": 8},
    sections=[{"kind": "hero-centered", "headline": "Baked fresh", "body": f"{NAME} bakes 12 kinds of eggless cake every day."},
              {"kind": "services-grid", "headline": "What we bake", "body": "Everything comes from our own family kitchen.",
               "items": [{"title": "Khari", "detail": "Crisp layers baked every single morning.", "icon": "wheat"},
                         {"title": "Cakes", "detail": "Eggless cakes for every family party.", "icon": "cake"}]},
              {"kind": "testimonial", "headline": "Kind words", "body": "not rendered"},
              {"kind": "contact", "headline": "Visit us", "body": "Come and see us in the shop today."},
              {"kind": "footer", "headline": NAME}])
WORD = {"hi": "\u0928\u092e\u0938\u094d\u0924\u0947", "gu": "\u0aa8\u0aae\u0ab8\u0acd\u0aa4\u0ac7"}


def fake(code, copy=None):
    """A translation that passes every check: script words, plus the name and numbers of the source."""
    return {k: " ".join([NAME] * (NAME in v) + numbers(v) + [WORD[code], WORD[code]]) for k, v in (copy or page_copy(BRIEF, SPEC)).items()}


def test_page_copy_has_no_owner_facts_and_round_trips():
    copy = page_copy(BRIEF, SPEC)
    assert "3.body" not in copy and "2.1.title" in copy and "Meera" not in str(copy) and "8-8" not in str(copy)
    place = SPEC.model_dump()
    place["sections"][4]["body"] = BRIEF.location
    assert "5.body" not in page_copy(BRIEF, DesignSpec(**place))
    assert translated(SPEC, copy).model_dump() == SPEC.model_dump()
    hindi = translated(SPEC, fake("hi"))
    assert hindi.sections[1].items[0].icon == "wheat" and WORD["hi"] in hindi.sections[1].items[0].title


def test_good_translation_passes_with_native_digits():
    made = fake("hi") | {"1.body": f"{NAME} \u0967\u0968 {WORD['hi']}"}
    assert translation_problems(page_copy(BRIEF, SPEC), made, "hi", NAME) == {}


@pytest.mark.parametrize("text,word", [
    (f"{NAME} 15 {WORD['hi']}", "numbers"),
    (f"{NAME} {WORD['hi']}", "numbers"),
    (f"{NAME} bakes 12 kinds of eggless cake every day.", "Hindi"),
    (f"{NAME} 12 {WORD['gu']}", "Hindi"),
    (f"12 {WORD['hi']}", "business name"),
    ("", "missing"),
    (f"{NAME} 12 " + WORD["hi"] * 60, "too long"),
])
def test_bad_translations_are_named(text, word):
    problems = translation_problems(page_copy(BRIEF, SPEC), fake("hi") | {"1.body": text}, "hi", NAME)
    assert list(problems) == ["1.body"] and word in problems["1.body"]


def test_translator_asks_again_only_for_the_failed_strings():
    asked = []

    def generate(prompt, system, schema):
        asked.append(schema["required"])
        return json.dumps(fake("hi") | ({"1.body": f"{NAME} 99"} if len(asked) == 1 else {}))
    made = translate(generate, BRIEF, SPEC, "hi")
    everything = [k for k, v in page_copy(BRIEF, SPEC).items() if v != NAME]  # the bare name is not sent
    assert asked == [everything, ["1.body"]] and made == fake("hi") | {"5.headline": NAME}
    with pytest.raises(DesignError, match="Hindi"):
        translate(lambda *a, **k: "{}", BRIEF, SPEC, "hi")


def test_headlines_get_no_added_full_stop_and_quotes_are_never_translated():
    made = translate(lambda *a, **k: json.dumps({k: v + " (cakes)।" for k, v in fake("hi").items()}), BRIEF, SPEC, "hi")
    assert not made["1.headline"].endswith("।") and made["1.body"].endswith("।") and "(" not in str(made)
    d = SPEC.model_dump()
    d["sections"][2]["headline"] = '"Best khari in town."'
    assert repair(DesignSpec(**d), BRIEF).sections[2].headline == "What customers say"
    assert repair(SPEC, BRIEF).sections[2].headline == "Kind words"


@pytest.mark.parametrize("code", LANGUAGES)
def test_every_language_entry_is_usable(code):
    lang = LANGUAGES[code]
    for text in (lang.native, lang.cta, lang.contact, lang.skip, lang.switcher, lang.error_notice, lang.menu_label, lang.more, lang.search, *lang.menu.values(), *lang.lists.values(), *lang.enquiry.values()):
        assert text and script_share(text, lang.script) == 1
    assert set(lang.menu) == set(ANCHORS.values()) - {"catalogue"} and set(lang.lists) == {"menu", "catalogue", "prices"} and set(lang.enquiry) == set(LANGUAGES["en"].enquiry)  # the list is called what the owner chose
    assert set(lang.fonts or ()) <= google_fonts()


def test_brief_refuses_unknown_languages_and_defaults_to_english():
    facts = BRIEF.model_dump(exclude={"languages"})
    assert BrandBrief(**facts).languages == ["en"]
    for bad in ([], ["xx"]):
        with pytest.raises(ValidationError):
            BrandBrief(**facts, languages=bad)


def test_each_language_gets_a_page_and_facts_stay_verbatim(tmp_path):
    site = assemble(BRIEF, SPEC, tmp_path, translations={"gu": fake("gu"), "hi": fake("hi")})
    pages = {p.name: p.read_text(encoding="utf-8") for p in (site / "src/pages").glob("*.astro")}
    assert set(pages) == {"index.astro", "en.astro", "hi.astro", "[...path].astro"}
    assert '<Layout lang="gu" ' in pages["index.astro"] and LANGUAGES["gu"].cta in pages["index.astro"]
    assert '<Layout lang="en" ' in pages["en.astro"] and "What we bake" in pages["en.astro"]
    data = json.loads((site / "src/site.json").read_text(encoding="utf-8"))
    assert [x["href"] for x in data["languages"]] == ["/", "/en/", "/hi/"]
    assert data["testimonials"] == BRIEF.testimonials and data["contact_details"] == "Open 8-8"
    assert "src/pages/hi.astro" in editable(site)
    with pytest.raises(ValueError, match="hi"):
        assemble(BRIEF, SPEC, tmp_path / "x", translations={"gu": fake("gu")})


def test_english_only_page_and_theme_are_unchanged():
    assert "<Layout sections=" in index_astro(SPEC) and "cta=" not in index_astro(SPEC)
    assert ":lang" not in tokens_to_theme(SPEC.style, ["en"]) and ':lang(hi)' in tokens_to_theme(SPEC.style, ["en", "hi"])


def test_design_node_translates_and_language_feedback_leaves_the_design_alone(tmp_path):
    calls = []

    def translate_fn(brief, spec, codes, feedback, previous):
        calls.append((codes, feedback))
        return {c: fake(c) for c in codes}
    proposed = []
    node = make_node(lambda b, f, p: proposed.append(f) or SPEC, tmp_path, translate_fn)
    first = node({"brief": BRIEF.model_dump()})
    html = Path(first["preview_path"]).read_text(encoding="utf-8")
    assert 'lang="gu"' in html and 'lang="hi"' in html and "Baked fresh" in html
    state = {"brief": BRIEF.model_dump(), **first, "revisions": ["x"]}
    node({**state, "feedback": "hi: softer words"})
    assert calls == [(["gu", "hi"], None), (["hi"], "softer words")] and proposed == [None]
    node({**state, "feedback": "darker red"})  # same copy back: approved wording is kept
    assert len(calls) == 2 and proposed == [None, "darker red"]
    with pytest.raises(DesignError):
        make_node(lambda b, f, p: SPEC, tmp_path)({"brief": BRIEF.model_dump()})


def test_a_letter_of_a_third_script_is_a_problem():
    good, bad = "\u0aab\u0acb\u0a95\u0abe\u0a9a\u0abf\u0aaf\u0abe", "\u0aab\u0acb\u0a95\u0abe\u091a\u0abf\u0aaf\u0abe"  # the second has a Devanagari letter
    check = lambda text: translation_problems({"a": "Focaccia"}, {"a": text}, "gu", "Kesar")
    assert check(good) == {} == check(good + " Pizza") and "\u091a" in check(bad)["a"]


def test_the_model_never_reads_the_business_name_and_code_puts_it_back():
    def model(prompt, system, schema):
        assert NAME not in prompt + system
        return json.dumps({k: v.replace(NAME, "{NAME}") for k, v in fake("hi").items()})
    want = fake("hi") | {"5.headline": NAME}
    assert translate(model, BRIEF, SPEC, "hi") == translate(model, BRIEF, SPEC, "hi", f"{NAME} sounds stiff", want) == want


def test_an_english_word_left_in_a_sentence_is_asked_again_and_never_stops_the_run():
    assert english_left(f"{NAME} CNC sandstone hello@kesar.in https://kesar.in", NAME, "GUJARATI") == ["sandstone"]
    assert english_left(WORD["gu"] + "astra" + WORD["gu"], NAME, "GUJARATI") == ["astra"]
    assert english_left("the bakery", NAME, "LATIN") == []
    asked, mixed = [], f"{NAME} 12 {WORD['hi']} khari {WORD['hi']}"
    def model(*answers):
        def generate(prompt, system, schema):
            asked.append(prompt)
            return json.dumps(fake("hi") | {"1.body": answers[min(len(asked), len(answers)) - 1]})
        return generate
    assert translate(model(mixed, fake("hi")["1.body"]), BRIEF, SPEC, "hi")["1.body"] == fake("hi")["1.body"]
    assert len(asked) == 2 and "still in English: khari" in asked[1]
    asked.clear()
    assert translate(model(mixed, mixed, ""), BRIEF, SPEC, "hi")["1.body"] == mixed and len(asked) == 3
