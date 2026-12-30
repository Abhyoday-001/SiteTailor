"""Section component menu: what the models see instead of component source.

Each entry: Astro component file, props, when to use, when not. `menu(brief)` drops sections
the brief cannot support (no photos -> no gallery, no quotes -> no testimonial).
"""
from typing import get_args

from sitetailor.schemas.brand_brief import BrandBrief
from sitetailor.schemas.design_spec import ARTWORKS, ICONS, SectionKind, figures

# kind: (component, props, when to use, when not)
CATALOG: dict[str, tuple[str, str, str, str]] = {
    "hero-split": ("HeroSplit", "headline, body (its panel shows the services section's icons by itself: no items here)",
                   "text left, icon panel right; practical services people book or visit: clinics, trades, gyms, rentals, shops",
                   "very long headlines; food, craft, law or creative brands"),
    "hero-centered": ("HeroCentered", "headline, body",
                      "one short, bold promise, over the owner's photo across the whole screen when there is one; apps, classes, tutoring, events and calm wellbeing brands",
                      "when the headline needs explaining"),
    "hero-editorial": ("HeroEditorial", "headline, body",
                       "headline across the page with the list of services below it, magazine feel; food, craft, heritage, hospitality, law, finance and studios",
                       "playful or technical brands"),
    "about": ("About", "headline, body", "the story: who runs it, since when (if given), what makes it theirs",
              "repeating the hero"),
    "numbers": ("Numbers", "headline (the figures come from the brief by themselves)",
                "a strip with the brief's own figures in large type; right after about", "never write figures into it"),
    "highlights": ("Highlights", "items (2-3: source, icon); shows the quoted words themselves, so quote phrases that read well alone",
                   "what makes this business a good choice, when the brief says so: how it works, who runs it, who it is for (family-run, small batches, helmets included)",
                   "repeating a service, or qualities the brief does not state"),
    "services-grid": ("ServicesGrid", "headline, body (one intro sentence), items (title, detail sentence, icon)",
                      "3-6 distinct offerings shown as icon cards", "fewer than 3 offerings"),
    "services-list": ("ServicesList", "headline, body (one intro sentence), items (title, detail sentence, icon)",
                      "2 offerings, or offerings that need reading rather than scanning", "never together with services-grid"),
    "services-rows": ("ServicesRows", "headline, body (one intro sentence), items (title, detail sentence, icon)",
                      "2-4 offerings that deserve a large picture each: craft, building, places to stay", "many small offerings"),
    "services-menu": ("ServicesMenu", "headline, body (one intro sentence), items (title, detail sentence, icon)",
                      "food and drink, sweets, treatments: names set large like a printed menu", "technical services"),
    "services-mosaic": ("ServicesMosaic", "headline, body (one intro sentence), items (title, detail sentence, icon)",
                        "3-6 offerings on an energetic page: gyms, studios, rentals, events", "formal businesses"),
    "testimonial": ("Testimonial", "headline (quotes come from the brief verbatim)",
                    "the owner supplied real customer quotes", "no quotes supplied: never invent reviews"),
    "gallery": ("Gallery", "headline, body (photos come from the brief)",
                "the owner supplied photos", "no photos supplied"),
    "contact": ("Contact", "headline, body (contact details come from the brief verbatim)",
                "always; how to reach or visit", "never omit"),
    "footer": ("Footer", "headline (usually the business name), body", "always, last", "never omit"),
}

RULES = ("Rules: first section is exactly one hero; each kind at most once; "
         "exactly one services section; only it and highlights have `items`; contact is required; footer is last; 4-8 sections in total; include about, and highlights whenever the brief states two or more qualities "
         "besides its services (how, by whom, for whom, where).")


def available(brief: BrandBrief) -> list[str]:
    kinds = list(get_args(SectionKind))
    if not brief.testimonials:
        kinds.remove("testimonial")
    if len(figures(brief)) < 2:
        kinds.remove("numbers")
    if not (brief.media_paths or brief.old_site_url):
        kinds.remove("gallery")
    return kinds


# Signature effects: never a default. name: (what it does, when it fits, when not)
EFFECTS = {
    "parallax-hero": ("the owner's photo behind the hero headline, with brand-colour shapes drifting on scroll", "brands that sell wonder, play or a place to visit",
                      "professional services (law, finance, medical), or when calm and trust matter most"),
    "scroll-reveal": ("sections slide gently into place as they scroll into view",
                      "playful, youthful or storytelling brands", "serious, formal or trust-first businesses"),
}


def menu(brief: BrandBrief) -> str:
    lines = [f"- {k} (props: {CATALOG[k][1]}): use for {CATALOG[k][2]}; not for {CATALOG[k][3]}"
             for k in available(brief)]
    effects = [f"- {k}: {d}; fits {y}; not for {n}" for k, (d, y, n) in EFFECTS.items()
               if k != "parallax-hero" or brief.media_paths]
    return ("Section menu (use only these kinds):\n" + "\n".join(lines) + "\n" + RULES +
            "\n\nHero background (`hero_background`): the page stays white, grey or black, so the brand colour "
            "stands out on buttons, icons and details. plain = page background, tint = soft grey, dark = black band for energy; brand = a large band in the primary "
            "colour, only when the client asks for it.\n"
            "Artwork (`artwork`), pick the one that pictures this kind of business, or none: "
            + "; ".join(f"{k} = {v}" if v else k for k, v in ARTWORKS.items()) + ".\n"
            "Icons for service items: " + ", ".join(ICONS) + "." +
            f"\n\nPhotos supplied by the owner: {len(brief.media_paths)}.\n"
            "Optional effects (most sites need none; leave `effects` empty unless motion clearly serves this "
            "brand, then pick one and give a reason about this business):\n" + "\n".join(effects))
