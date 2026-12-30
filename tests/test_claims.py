"""Invented claims from real benchmark runs (Dec 2026) must not reach a page, whatever the model answers."""
import json

import pytest
from test_design_workflow import BRIEF as BAKERY
from test_design_workflow import GOOD

from sitetailor.graph.nodes.design_director import propose
from sitetailor.graph.nodes.refine import new_words
from sitetailor.schemas.brand_brief import BrandBrief, Service
from sitetailor.schemas.claims import (
    _offers,
    drop_repeated_about,
    finish,
    ground,
    known_words,
    unsupported,
)
from sitetailor.schemas.design_spec import (
    DesignSpec,
    contrast,
    design_problems,
    figures,
    highlight_phrases,
    repair,
    tint,
)
from sitetailor.schemas.translation import page_copy


def brief(summary, theme="warm", contact=None):
    return BrandBrief(company_name="Test Shop", business_summary=summary, location="Pune, India", theme=theme, contact_details=contact)


@pytest.mark.parametrize("summary, claim", [
    ("Plant nursery selling indoor plants, pots and organic compost.", "Our products are organic and safe for your home and pets."),
    ("Cloud kitchen delivering healthy rice and noodle bowls.", "We make every bowl from scratch, never relying on frozen shortcuts."),
    ("Motorbike and scooter rentals for tourists, with helmets included.", "Every rental includes a certified helmet."),
    ("Organic grocery store with farm-fresh vegetables and local honey.", "Raw honey collected from hives in the Chennai district."),
    ("Family dental clinic offering check-ups and braces.", "Trusted locally by thousands of patients."),
    ("Tea stall turned cafe serving cutting chai.", "Strong black tea brewed with cardamom and condensed milk."),
    ("Yoga studio offering hatha yoga classes.", "Contact us via phone or email for classes."),
    ("Bakery making khari.", "We make custom khari."),
    ("Coding classes for kids.", "Call the number listed below to book a slot."),
])
def test_real_invented_claims_are_caught(summary, claim):
    assert unsupported(claim, known_words(brief(summary)))


@pytest.mark.parametrize("summary, contact, text", [
    ("Family-run bakery making eggless cakes, khari and fresh sourdough.", None, "We are a family bakery. Visit us for eggless cakes and fresh khari."),
    ("Motorbike and scooter rentals for tourists, by the day or week, with helmets included.", None, "Rent a scooter by the day or the week. Helmets are included."),
    ("Plumbing repairs for homes.", "+91 98765 43210", "Call us about your home repair."),
])
def test_copy_from_the_brief_passes(summary, contact, text):
    assert unsupported(text, known_words(brief(summary, contact=contact))) == []


def everything_grounded(spec, b, *approved):
    known = known_words(b, *approved)
    return {k: w for k, v in page_copy(b, spec).items() if (w := unsupported(v, known))} == {}


@pytest.mark.parametrize("rewrite", [None, lambda bad: {}, lambda bad: dict.fromkeys(bad, "Award-winning and certified since 1990."),
                                     lambda bad: dict.fromkeys(bad, 7)])
def test_nothing_unsupported_is_left_even_when_the_model_does_not_cooperate(rewrite):
    spec = ground(DesignSpec(**GOOD), BAKERY, rewrite)
    assert everything_grounded(spec, BAKERY)
    assert all(s.headline for s in spec.sections)
    assert not [p for p in design_problems(spec, BAKERY) if "detail" not in p]  # still a complete page


def test_a_good_rewrite_is_used_and_only_the_bad_strings_are_asked():
    d = json.loads(json.dumps(GOOD))
    hero = d["sections"][0]
    hero["headline"], hero["body"] = "Visit our bakery", "Certified by leading nutrition experts across the whole country."
    seen = []

    def rewrite(bad):
        seen.append(bad)
        return {k: f"Come and visit {BAKERY.company_name} in {BAKERY.location} today." for k in bad}
    spec = ground(DesignSpec(**d), BAKERY, rewrite)
    assert "1.body" in seen[0] and "Certified" in seen[0]["1.body"][1]
    assert ("1.headline" in seen[0]) == bool(unsupported("Visit our bakery", known_words(BAKERY)))
    assert spec.sections[0].body.startswith("Come and visit") and len(seen) == 1


def test_what_the_owner_says_in_feedback_counts_as_a_fact():
    asked = []

    def generate(prompt, schema=None, **kw):
        if "sections" in schema["properties"]:
            d = json.loads(json.dumps(GOOD))
            d["sections"][0]["body"] = "Our bakery uses certified organic flour, and we want you to visit."
            return json.dumps(d)
        asked.append(prompt)
        return "{}"
    kept = propose(generate, BAKERY, feedback="say we use certified organic flour", previous=DesignSpec(**GOOD))
    assert "certified organic flour" in kept.sections[0].body
    assert "certified" not in propose(generate, BAKERY).sections[0].body and asked


def test_an_automatic_fix_may_not_add_a_claim_after_approval():
    def page(text):
        return {"sections": {"desktop": [{"key": "0:section", "text": text}]}}
    assert new_words(page("Eggless cakes in Pune"), page("Award-winning eggless cakes in Pune")) == ["Award", "winning"]
    assert new_words(page("Eggless cakes in Pune"), page("Visit us in Pune for eggless cakes")) == []
    assert new_words(page("ખારી"), page("ખારી શ્રેષ્ઠ"))  # other scripts too


def test_a_stub_left_by_a_rewrite_is_dropped():
    spec = ground(DesignSpec(**GOOD), BAKERY, lambda bad: dict.fromkeys(bad, "Eggless cakes."))
    details = [i.detail for s in spec.sections for i in s.items]
    assert details and not any(details)


def test_cards_do_not_repeat_each_other_and_short_bodies_are_filled():
    b = brief("Two-partner law practice for property disputes, family law and contract review, for small businesses.")
    d = json.loads(json.dumps(GOOD))
    services = next(s for s in d["sections"] if s["kind"].startswith("services"))
    services["body"] = "Our services"
    every = "Property disputes, family law and contract review."
    services["items"] = [{"source": q, "title": q.capitalize(), "detail": t, "icon": "check"} for q, t in
                         (("property disputes", every), ("family law", every), ("contract review", "Contract review for small businesses."))]
    fixed = repair(DesignSpec(**d), b)
    assert not [p for p in design_problems(fixed, b) if "services" in p]  # real run: three tries, then a crash
    made = next(s for s in ground(fixed, b).sections if s.kind.startswith("services"))
    assert [i.detail for i in made.items] == ["", "", "Contract review for small businesses."]


def test_the_brief_form_is_not_quoted():
    assert unsupported("Our shop has a warm theme.", known_words(brief("Bakery making khari."))) == ["theme"]


def test_highlight_phrases_are_whole():
    app = highlight_phrases(brief("Project tracking app for small construction contractors: sites and crews in one place."))
    assert "Project tracking app" in app and not any(p.endswith("small construction") for p in app)
    assert {"helmets included", "by the day or week"} <= set(highlight_phrases(
        brief("Motorbike and scooter rentals for tourists, by the day or week, with helmets included.")))
    assert "Family-run bakery" in highlight_phrases(brief("Family-run bakery making eggless cakes."))


def test_owner_photos_are_always_shown_and_contact_facts_are_not_printed_twice():
    b = brief("Family-run bakery making eggless cakes and khari.", contact="12 Station Road\nPhone: 98765 43210").model_copy(
        update={"media_paths": ["a.jpg", "b.jpg"]})
    d = json.loads(json.dumps(GOOD))
    next(s for s in d["sections"] if s["kind"] == "contact")["body"] = "12 Station Road Phone: 98765 43210. Visit us today."
    spec = ground(repair(DesignSpec(**d), b), b)
    kinds = [s.kind for s in spec.sections]
    assert kinds.count("gallery") == 1 and kinds.index("gallery") < kinds.index("contact")
    assert "Station" not in next(s.body for s in spec.sections if s.kind == "contact")


def test_numbers_strip_shows_only_the_briefs_own_figures():
    def strip(text):
        return [(i.title, i.detail) for i in figures(brief(text))]
    assert strip("Family firm, three generations in Siddhpur, five machines owned by us. Over 1,200 projects completed for trusts.") == [
        ("3", "generations"), ("5", "machines"), ("1,200+", "projects completed")]
    assert strip("4 star resort on ten acres of woodland, 170 km from Mumbai.") == [
        ("4", "star resort"), ("10", "acres of woodland"), ("170", "km from Mumbai")]
    assert strip("Since 2004, classes 6 to 10, kids aged 7 to 12, 24/7 help, open 9 am to 5 pm, about 40 seats, ₹500 lunches, two-partner firm.") == []
    b = brief("Family bakery, three generations in Pune, baking eggless cakes and khari in five ovens.")
    spec = repair(DesignSpec(**GOOD), b)
    kinds = [s.kind for s in spec.sections]
    assert kinds.count("numbers") == 1 and [i.title for s in ground(spec, b).sections if s.kind == "numbers" for i in s.items] == ["3", "5"]
    ten = brief("Family bakery on ten acres of woodland, 4 star cakes and khari, 170 km from Mumbai.")
    assert not [p for p in design_problems(repair(DesignSpec(**GOOD), ten), ten) if "not in the brief" in p]
    assert next(s.headline for s in ground(spec, b).sections if s.kind == "numbers") == "In numbers"
    gone = spec.model_copy(update={"sections": [s for s in spec.sections if s.kind != "numbers"]})
    assert "numbers" not in [s.kind for s in repair(gone, b, add=False).sections]  # the owner asked it away
    assert "numbers" not in [s.kind for s in repair(spec, brief("Family bakery making cakes and khari.")).sections]


def test_about_does_not_say_the_hero_again():
    b = brief("Family-run bakery in Pune making eggless cakes and khari. Takes custom orders for birthdays, weddings and office parties.")
    d = json.loads(json.dumps(GOOD))
    for s in d["sections"]:
        if s["kind"].startswith("hero") or s["kind"] == "about":
            s["body"] = "Family-run bakery in Pune making eggless cakes and khari for you."
    if not any(s["kind"] == "about" for s in d["sections"]):
        d["sections"].insert(1, {"kind": "about", "headline": "About us", "body": d["sections"][0]["body"]})
    spec = repair(DesignSpec(**d), b)

    def about(rewrite=None, approved=()):
        return next(s.body for s in ground(spec, b, rewrite, approved).sections if s.kind == "about")
    new = "Ask us about custom orders for birthdays, weddings and office parties."
    assert about(lambda bad: {k: new for k, (_, why) in bad.items() if isinstance(why, str)}) == new
    assert about(lambda bad: {k: t for k, (t, _) in bad.items()}).startswith("Takes custom orders")  # rewrite no better: the brief is divided
    d["sections"][next(n for n, s in enumerate(d["sections"]) if s["kind"].startswith("services"))]["body"] = d["sections"][0]["body"]
    said = [s.body for s in ground(repair(DesignSpec(**d), b), b).sections if s.kind.startswith("services")]
    assert said == [""]
    same = next(s.body for s in spec.sections if s.kind == "about")
    assert about(approved=(same,)) == same


def test_one_fact_briefs_say_it_once():
    b = brief("Family dental clinic offering check-ups, cleaning, fillings and braces.")
    d = json.loads(json.dumps(GOOD))
    for s in d["sections"]:
        s.pop("items", None)
    full = "We offer check-ups, cleaning, fillings and braces at our family dental clinic."
    d["sections"] = [{"kind": "hero-split", "headline": full, "body": full}, {"kind": "about", "headline": full, "body": full},
                     {"kind": "services-list", "headline": "Our services", "body": full, "items": [
                         {"source": x, "title": t, "detail": "", "icon": "check"} for x, t in (("cleaning", "Cleaning"), ("fillings", "Fillings"), ("dental clinic", b.company_name))]},
                     {"kind": "contact", "headline": "Visit us", "body": f"{b.company_name} | {b.location}, visit us there today please."},
                     {"kind": "footer", "headline": b.company_name}]
    hero, about, services, contact, _ = ground(repair(DesignSpec(**d), b), b).sections
    assert (hero.headline, hero.body) == (b.company_name, f"Cleaning and fillings in {b.location}.")
    assert (about.headline, about.body, services.body) == ("About us", b.business_summary, "")
    assert [i.title for i in services.items] == ["Cleaning", "Fillings"] and contact.body.startswith("Get in touch")


def test_long_briefs_give_short_texts_and_whole_highlights():
    b = brief("See the hidden data in photos before you share them. Send notes that open once. Family-run since the start. Made in Pune with care.")
    assert not [p for p in highlight_phrases(b) if "you" in p.split()]
    d = json.loads(json.dumps(GOOD))
    d["sections"].insert(1, {"kind": "about", "headline": "About us", "body": "Certified experts guarantee flawless award-winning excellence."})
    about = next(s.body for s in ground(repair(DesignSpec(**d), b), b).sections if s.kind == "about")
    assert about.count(".") <= 2


def test_a_service_does_not_come_back_as_a_highlight():
    b = brief("Free bakery tools, hide an encrypted message inside an image, family-run shop with small daily batches, eggless cakes and khari.")
    d = json.loads(json.dumps(GOOD))
    d["sections"] = [s for s in d["sections"] if s["kind"] != "highlights"]
    grid = next(s for s in d["sections"] if s["kind"].startswith("services"))
    grid["items"][0] = {"source": "hide an encrypted message", "title": "Hide a message", "detail": "Hide an encrypted message inside an image.", "icon": "key"}
    d["sections"].insert(1, {"kind": "highlights", "headline": "Why choose us", "items": [
        {"source": x, "icon": "check"} for x in ("encrypted message inside an image", "Free bakery tools", "family-run shop")]})
    shown = [i.title for s in repair(DesignSpec(**d), b).sections if s.kind == "highlights" for i in s.items]
    assert shown == ["Free bakery tools", "Family-run shop"]


def test_offers_are_the_briefs_words_and_audiences_are_not_for_sale():
    b = brief("Motorbike and scooter rentals for tourists, by the day or week, with helmets included.")
    d = json.loads(json.dumps(GOOD))
    for s in d["sections"]:
        s.pop("items", None)
    full = "Motorbike and scooter rentals for tourists, by the day or week, with helmets included."
    items = [{"source": x, "title": t, "detail": e, "icon": "spool"} for x, t, e in (
        ("Motorbike", "Motorbike", "We make a motorbike."), ("scooter rentals", "Scooter", ""), ("tourists", "Tourists", ""), ("helmets", "Helmets", "Motorbike, scooter and helmets."))]
    d["sections"] = [{"kind": "hero-split", "headline": "Rentals", "body": full}, {"kind": "about", "headline": f"Welcome to {b.company_name}", "body": full},
                     {"kind": "services-list", "headline": b.location, "body": "", "items": items},
                     {"kind": "contact", "headline": "Visit us", "body": "Visit us and ask us about anything you need."}, {"kind": "footer", "headline": b.company_name}]
    hero, about, services, *_ = ground(repair(DesignSpec(**d), b), b).sections
    assert hero.body == f"Motorbike, scooter rentals and helmets in {b.location}."
    assert [(i.title, i.icon, i.detail) for i in services.items] == [("Motorbike", "motorbike", ""), ("Scooter", "key", ""), ("Helmets", "shield-check", "")]
    assert (about.headline, services.headline) == ("About us", "What we offer")


def test_primary_text_is_readable_on_the_soft_grey_and_sentences_are_not_typewritten():
    d = json.loads(json.dumps(GOOD))
    d["style"]["palette"] |= {"surface": "#FFFFFF", "ink": "#1A1A1A", "primary": "#E8590C"}
    d["style"]["typography"] |= {"heading": "Space Grotesk", "body": "Space Mono"}
    style = repair(DesignSpec(**d), brief("Family dental clinic offering check-ups, cleaning, fillings and braces.")).style
    assert contrast(style.palette.primary, tint(style.palette)) >= 4.5 and tint(style.palette) == "#F1F1F1"
    assert style.typography.body == "Space Grotesk"


def test_offers_read_as_phrases_and_a_card_that_sums_up_the_others_goes():
    def page(summary, *cards):
        d = json.loads(json.dumps(GOOD))
        b = brief(summary)
        items = [{"source": s, "title": t, "detail": "", "icon": "spool"} for s, t in cards]
        d["sections"] = [{"kind": "hero-split", "headline": "Studio", "body": summary}, {"kind": "about", "headline": "About us", "body": summary},
                         {"kind": "services-list", "headline": "What we offer", "body": "", "items": items},
                         {"kind": "contact", "headline": "Visit us", "body": "Visit us and ask us about anything you need."}, {"kind": "footer", "headline": b.company_name}]
        done = ground(repair(DesignSpec(**d), b), b).sections
        return done[0].body, [i.title for i in done[2].items]

    yoga = "Small yoga studio offering hatha and prenatal yoga classes and weekend breathing workshops."
    assert page(yoga, ("hatha", "Hatha Yoga"), ("prenatal", "Prenatal Yoga"), ("breathing", "Weekend Breathing Workshops"))[0] == \
        "Hatha yoga, prenatal yoga and weekend breathing workshops in Pune, India."
    loom = "Handloom saree and stole studio working directly with weavers in Patan and Kutch."
    assert page(loom, ("saree", "Sarees"), ("stole", "Stoles"), ("Handloom saree and stole", "Handloom saree and stole"))[1] == ["Sarees", "Stoles"]


def test_the_owners_sentences_need_no_intro_above_them():
    b = brief("Family dental clinic offering check-ups, cleaning and fillings.").model_copy(update={"services": [
        Service(name="Cleaning", detail="Removes tartar."), Service(name="Fillings", detail="Repair decay.")]})
    d = json.loads(json.dumps(GOOD))
    next(s for s in d["sections"] if s["kind"].startswith("services"))["body"] = "Removing tartar and repairing decay."
    cards = next(s for s in repair(DesignSpec(**d), b).sections if s.kind.startswith("services"))
    assert cards.body == "" and [(i.icon, i.detail) for i in cards.items] == [("droplets", "Removes tartar."), ("shield-check", "Repair decay.")]


@pytest.mark.parametrize("about", ["Asha bakes, Ravi delivers.", "Asha started the bakery at home in 1998. Ravi, her son, now runs the oven and knows most customers by name."])
@pytest.mark.parametrize("model_wrote_one", [True, False])
def test_the_owners_about_text_is_shown_as_written(about, model_wrote_one):
    d = json.loads(json.dumps(GOOD))
    d["sections"] = [s for s in d["sections"] if s["kind"] != "about"]
    if model_wrote_one:
        d["sections"].insert(1, {"kind": "about", "headline": "About us", "body": "We are a family bakery and you can visit us."})
    spec = propose(lambda p, **kw: json.dumps(d), BAKERY.model_copy(update={"about": about}))
    assert [s.body for s in spec.sections if s.kind == "about"] == [about]


def test_an_about_text_that_adds_nothing_is_left_out():
    b = brief("Tax filing, audits and bookkeeping for shops.")
    d = json.loads(json.dumps(GOOD))
    item = {"icon": "check", "detail": ""}
    d["sections"] = [{"kind": "hero-split", "headline": "Tax filing and audits", "body": "Tax filing, audits and bookkeeping for shops in Pune."},
                     {"kind": "about", "headline": "About us", "body": "Test Shop offers tax filing, audits and bookkeeping for shops."},
                     {"kind": "services-list", "headline": "What we offer", "body": "", "items": [
                         {**item, "source": "Tax filing", "title": "Tax filing"}, {**item, "source": "audits", "title": "Audits"}]},
                     {"kind": "contact", "headline": "Get in touch", "body": "Get in touch with Test Shop to ask."},
                     {"kind": "footer", "headline": "Test Shop", "body": ""}]
    spec = DesignSpec(**d)
    assert "about" not in [s.kind for s in drop_repeated_about(spec, b).sections]
    d["sections"][1]["body"] = "A family of accountants started this firm for market traders."
    assert "about" in [s.kind for s in drop_repeated_about(DesignSpec(**d), b).sections]


def test_highlights_end_with_a_whole_phrase_and_the_hero_names_every_service():
    assert "rotating vegetarian thalis made fresh each morning" in (h := highlight_phrases(brief("Lunch delivery: rotating vegetarian thalis made fresh each morning.")))
    assert not any(x.endswith(" each") for x in h)
    b = brief("Plumbing, electrical and carpentry repairs for homes.").model_copy(update={"services": [
        Service(name="Plumbing repairs"), Service(name="Electrical repairs"), Service(name="Carpentry repairs")]})
    assert _offers(DesignSpec(**GOOD), b) == "Plumbing repairs, Electrical repairs and Carpentry repairs in Pune, India."


def test_the_hero_says_what_the_business_offers_and_nothing_tells_the_owners_story_again():
    about = "This clinic is led by Priya, who played badminton until an injury. You see the same therapist on every visit after a phone call."
    b = brief("Physiotherapy clinic for sports injuries, back pain and rehabilitation.").model_copy(update={"about": about})
    d = json.loads(json.dumps(GOOD))
    item = {"icon": "check", "detail": ""}
    d["sections"] = [{"kind": "hero-split", "headline": "Test Shop", "body": "You see the same therapist on every visit."},
                     {"kind": "highlights", "headline": "Why choose us", "items": [{**item, "source": "back pain", "title": "Back pain"}, {**item, "source": "sports injuries", "title": "Sports injuries"}]},
                     {"kind": "about", "headline": "Priya plays badminton", "body": about},
                     {"kind": "services-list", "headline": "What we offer", "body": "", "items": [
                         {**item, "source": "back pain", "title": "Back pain"}, {**item, "source": "sports injuries", "title": "Sports injuries"}]},
                     {"kind": "contact", "headline": "Get in touch", "body": "Call us and see the therapist."},
                     {"kind": "footer", "headline": "Test Shop", "body": ""}]
    hero, story, services, contact, _ = finish(DesignSpec(**d), b).sections  # the highlights only said the hero again
    assert (hero.headline, hero.body) == ("Physiotherapy clinic in Pune", "For sports injuries, back pain and rehabilitation.")
    assert (story.headline, story.body) == ("About us", about) and contact.body == "Get in touch with Test Shop to ask about back pain or sports injuries."
    assert services.kind == "services-list"  # names without a sentence keep the layout; the template sets them large
    d["sections"][3]["items"] = [{**item, "source": x.lower(), "title": x} for x in ("Send notes", "Hide a message")]
    tool = b.model_copy(update={"business_summary": "Free privacy tools. You can send notes that open once and hide a message inside an image."})
    assert finish(DesignSpec(**d), tool).sections[-2].body == "Get in touch with Test Shop to ask about anything."  # not "about send notes"
    told = b.model_copy(update={"services": [Service(name=n, detail="We ask about your sport and plan each week with you.") for n in ("Back pain", "Sports injuries", "Pilates")]})
    d["sections"][0]["headline"] = "Plan your week"  # words from a detail, nothing on offer
    hero, *_, contact, _ = finish(DesignSpec(**d), told).sections
    assert hero.headline == "Physiotherapy clinic in Pune"
    assert contact.body == "Get in touch with Test Shop to ask about back pain, sports injuries or Pilates."
    d["sections"][0].update(headline="Back on the court", body="We help with back pain and sports injuries in Pune.")
    kept = finish(DesignSpec(**d), b).sections[0]
    assert (kept.headline, kept.body) == ("Back on the court", "We help with back pain and sports injuries in Pune.")


def test_a_name_with_initials_is_not_cut_into_two_sentences():
    from sitetailor.schemas.design_spec import SENTENCE_END
    assert SENTENCE_END.split("A.B. Sharma builds temples. They carve stone! Since 1950.") == ["A.B. Sharma builds temples.", "They carve stone!", "Since 1950."]
    assert SENTENCE_END.split("Clinics in Boston and Washington, DC. Book a visit.") == ["Clinics in Boston and Washington, DC.", "Book a visit."]
