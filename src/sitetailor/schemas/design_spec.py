"""Design proposal the human approves: style tokens + ordered sections with draft copy."""
import colorsys
import difflib
import re
from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from sitetailor.schemas.brand_brief import BrandBrief

SENTENCE_END = re.compile(r"(?<=[.!?])(?<!\b[A-Z]\.)\s+")  # not after an initial: "A.B. Sharma"

HEX = r"^#[0-9a-fA-F]{6}$"


class Palette(BaseModel):
    surface: str = Field(pattern=HEX, description="page background: white, near-white, or near-black")
    ink: str = Field(pattern=HEX, description="main text colour")
    primary: str = Field(pattern=HEX, description="brand colour for buttons, icons and small highlights")
    accent: str = Field(pattern=HEX, description="secondary brand colour, used sparingly")
    muted: str = Field(pattern=HEX, description="secondary text and borders")


class Typography(BaseModel):
    heading: str = Field(description="Google Fonts family for headings")
    body: str = Field(description="Google Fonts family for body text")
    scale_ratio: float = Field(ge=1.1, le=1.6, description="type scale ratio")

    @field_validator("heading", "body")
    @classmethod
    def family_name_only(cls, v: str) -> str:
        return v.split(":")[0].strip()  # models sometimes append a weight, e.g. "Lora: 400"


    @field_validator("scale_ratio", mode="before")
    @classmethod
    def clamp_scale(cls, v):  # not worth a re-ask: models answer 1.0 or 1.618; above 1.33 section headings outgrow their column
        return min(1.33, max(1.1, v)) if isinstance(v, (int, float)) else v


class StyleTokens(BaseModel):
    palette: Palette
    typography: Typography
    radius_px: int = Field(ge=0, le=32)
    spacing_unit_px: int = Field(ge=4, le=12)

    @field_validator("spacing_unit_px", mode="before")
    @classmethod
    def room_to_breathe(cls, v):  # below 7 whole pages looked cramped
        return min(12, max(7, v)) if isinstance(v, (int, float)) else v


SectionKind = Literal[
    "hero-split", "hero-centered", "hero-editorial",
    "about", "numbers", "highlights", "services-grid", "services-list", "services-rows", "services-menu", "services-mosaic", "testimonial", "gallery",
    "contact", "footer",
]


# Lucide icons a service item may use; templates/astro-onepage/src/components/Icon.astro has the same list.
ICONS = tuple("""
cake cupcake croissant cooking-pot coffee utensils soup salad apple wheat milk fish
leaf sprout flower-2 tree-palm shovel recycle
scissors shirt spool gem
camera video palette pen-tool paintbrush paint-roller monitor smartphone code globe mic music
chart-column calculator receipt-text file-text scale landmark briefcase wallet handshake users user
baby graduation-cap book-open pencil flask-conical rocket puzzle
dumbbell heart-pulse activity stethoscope brain hand bone pill glasses paw-print dog cat
house sofa washing-machine key bed map-pin mountain sun sailboat plane bike motorbike car truck package shopping-bag store gift
wrench hammer plug droplets lightbulb zap shield-check clock calendar-days clipboard-check clipboard-list message-circle phone star heart sparkles check
""".split())  # noqa: SIM905 (a 97-line list literal reads worse)


class Item(BaseModel):
    # every field is required of the model; the defaults only let specs saved before those fields existed load
    model_config = ConfigDict(json_schema_extra={"required": ["source", "title", "detail", "icon"]})
    source: str = Field("", description="the words in the business summary that name this offering, copied exactly")
    title: str = Field(description="the offering in 1-5 words")
    detail: str = Field("", description="one plain sentence about it, using only facts from the brief")
    icon: Literal[ICONS] = Field("check", description="the icon that pictures this offering best")

    @model_validator(mode="before")
    @classmethod
    def from_plain_line(cls, v):
        if isinstance(v, str):
            return {"title": v}
        return {"title": v["source"], **v} if isinstance(v, dict) and "source" in v else v  # highlights are only a quote


class Section(BaseModel):
    kind: SectionKind
    headline: str = Field(min_length=3)
    body: str = ""
    items: list[Item] = Field([], max_length=6, description="services: 2-6 offerings; highlights: 2-3 qualities; empty otherwise")


EffectName = Literal["parallax-hero", "scroll-reveal"]


class Effect(BaseModel):
    name: EffectName
    reason: str = Field(description="why this effect serves this particular business and its customers")


# Drawn artwork per kind of business: templates/astro-onepage/src/components/art/<name>.astro. name: when it fits (short: the design prompt is nearly full; empty when the name says it).
ARTWORKS = {
    "temple": "temples, stone carving", "barbell": "gyms", "bakery": "bakeries, sweets", "rocket": "science or coding for children",
    "scales": "law firms", "tooth": "dentists", "screens": "software, online tools", "tiffin": "restaurants, cooked meals",
    "bowl": "noodle or rice bowls", "plants": "nurseries, florists", "pets": "vets, pet shops", "tea": "cafes, tea stalls", "books": "tutoring, schools",
    "loom": "sarees, weaving, fabrics", "tools": "plumbing, electrical, carpentry", "lotus": "yoga, meditation, spa",
    "studio": "design or architecture studios", "produce": "grocery, farm shops", "scooter": "motorbike or scooter rental, travel",
    "ledger": "accountants, finance", "camera": "photographers", "sewing": "tailors, boutiques", "haveli": "hotels, homestays",
    "spine": "physiotherapy", "bicycle": "", "car": "garages, car rental, driving schools", "salon": "hair, beauty, barbers",
    "furniture": "", "jewellery": "", "clinic": "doctors, pharmacies", "house": "builders, real estate",
    "music": ""}
# How that kind of page is put together, so that a gym and a bakery are not the same page in other words:
# hero, its background, how services are shown, and the order between hero and contact (kinds not named come after these).
# Wide drawings stand under a centred hero, square ones beside a split or editorial one.
COMPOSITIONS = {
    "temple": ("hero-centered", "plain", "services-rows", ("numbers", "about", "services", "gallery", "highlights", "testimonial")),
    "barbell": ("hero-split", "dark", "services-mosaic", ("services", "about", "numbers", "highlights", "testimonial", "gallery")),
    "bakery": ("hero-centered", "tint", "services-menu", ("services", "testimonial", "about", "highlights", "gallery", "numbers")),
    "rocket": ("hero-split", "tint", "services-mosaic", ("highlights", "services", "about", "gallery")),
    "scales": ("hero-editorial", "plain", "services-list", ("about", "services", "highlights")),
    "tooth": ("hero-split", "tint", "services-grid", ("services", "about", "highlights")),
    "screens": ("hero-centered", "tint", "services-grid", ("highlights", "services", "about")),
    "tiffin": ("hero-split", "plain", "services-menu", ("about", "services", "highlights")),
    "bowl": ("hero-split", "tint", "services-mosaic", ("services", "about", "highlights")),
    "plants": ("hero-centered", "plain", "services-mosaic", ("about", "services", "highlights")),
    "pets": ("hero-centered", "tint", "services-grid", ("about", "services", "highlights")),
    "tea": ("hero-split", "dark", "services-menu", ("services", "testimonial", "about", "highlights")),
    "books": ("hero-editorial", "tint", "services-list", ("highlights", "services", "about")),
    "loom": ("hero-editorial", "plain", "services-rows", ("about", "highlights", "services")),
    "tools": ("hero-split", "dark", "services-list", ("services", "highlights", "about")),
    "lotus": ("hero-centered", "plain", "services-menu", ("services", "about", "highlights")),
    "studio": ("hero-editorial", "dark", "services-mosaic", ("services", "highlights", "about")),
    "produce": ("hero-centered", "tint", "services-grid", ("services", "highlights", "about")),
    "scooter": ("hero-centered", "plain", "services-rows", ("services", "highlights", "about")),
    "ledger": ("hero-split", "plain", "services-list", ("services", "about", "highlights")),
    "camera": ("hero-editorial", "dark", "services-rows", ("services", "about", "highlights")),
    "sewing": ("hero-split", "tint", "services-grid", ("highlights", "about", "services")),
    "haveli": ("hero-centered", "tint", "services-rows", ("about", "services", "highlights")),
    "spine": ("hero-split", "plain", "services-mosaic", ("about", "highlights", "services")),
    "bicycle": ("hero-centered", "tint", "services-grid", ("services", "about", "highlights")),
    "car": ("hero-centered", "plain", "services-list", ("services", "highlights", "about")),
    "salon": ("hero-centered", "tint", "services-menu", ("about", "services", "highlights")),
    "furniture": ("hero-centered", "plain", "services-mosaic", ("services", "about", "highlights")),
    "jewellery": ("hero-editorial", "plain", "services-rows", ("services", "highlights", "about")),
    "clinic": ("hero-split", "tint", "services-list", ("about", "services", "highlights")),
    "house": ("hero-split", "plain", "services-rows", ("services", "about", "highlights")),
    "music": ("hero-editorial", "dark", "services-menu", ("about", "services", "highlights")),
}


class DesignSpec(BaseModel):
    model_config = ConfigDict(json_schema_extra={"required": ["rationale", "style", "hero_background", "artwork", "sections"]})
    rationale: str = Field(description="why this direction fits this business, place and audience")
    style: StyleTokens
    hero_background: Literal["brand", "tint", "plain", "dark"] = Field(
        "plain", description="see the section menu; brand only when the client asks")
    artwork: Literal[*ARTWORKS, "none"] = Field("none", description="the drawing that pictures this kind of business; none if no drawing clearly fits")
    sections: list[Section] = Field(min_length=4, max_length=9)
    effects: list[Effect] = Field([], description="usually empty; at most one, only if motion serves this brand")


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio between two #rrggbb colours."""
    def lum(h):
        rgb = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b_ = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b_
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _fit(fg: str, bg: str, minimum: float) -> str:
    """Shift fg's lightness away from bg (same hue/saturation) until the contrast reaches minimum."""
    h, l, s = colorsys.rgb_to_hls(*(int(fg[i:i + 2], 16) / 255 for i in (1, 3, 5)))
    step = -0.01 if contrast(bg, "#000000") > contrast(bg, "#ffffff") else 0.01  # light bg -> darken
    while contrast(fg, bg) < minimum and 0 < l < 1:
        l = min(1, max(0, l + step))
        fg = "#" + "".join(f"{round(c * 255):02X}" for c in colorsys.hls_to_rgb(h, l, s))
    return fg


def fit_primary(colour: str, surface: str, shade: str) -> str:
    """The main colour, readable on both of the page's backgrounds and under the surface colour (buttons)."""
    return _fit(_fit(colour, surface, 4.5), shade, 4.5)


def tint(p: Palette, bold: bool = False) -> str:
    """Soft shade for alternate sections, as strong as readable text allows: grey, or a wash of the primary on a bold page."""
    over, most = (p.primary, 12) if bold else (p.ink, 6)
    def mix(a):
        return "#" + "".join(f"{round(int(p.surface[i:i + 2], 16) * (1 - a) + int(over[i:i + 2], 16) * a):02X}"
                             for i in (1, 3, 5))
    steps = (mix(n / 100) for n in range(most, 0, -1))
    return next((t for t in steps if contrast(p.ink, t) >= 4.5 and contrast(p.primary, t) >= 3), p.surface.upper())


def is_light(colour: str) -> bool:
    return contrast(colour, "#000000") > contrast(colour, "#ffffff")


def _neutral(colour: str, spread: int, background: bool = False) -> str:
    """The colour with its channels at most `spread` apart (a hint of the hue stays); a background also goes near white or black."""
    rgb = [int(colour[i:i + 2], 16) for i in (1, 3, 5)]
    mid, gap = (max(rgb) + min(rgb)) / 2, max(rgb) - min(rgb)
    k = min(1, spread / gap) if gap else 0
    to = (max(mid, 244) if is_light(colour) else min(mid, 26)) if background else mid
    return "#" + "".join(f"{min(255, max(0, round(to + (c - mid) * k))):02X}" for c in rgb)


def calm(spec: DesignSpec) -> DesignSpec:
    """The default look: white, grey or black areas, so the brand colour is left for what should stand out."""
    p = spec.style.palette
    p = p.model_copy(update={"surface": _neutral(p.surface, 6, background=True), "ink": _neutral(p.ink, 24)})
    return spec.model_copy(update={"style": spec.style.model_copy(update={"palette": p})})


# Words in the brief that name the trade; the model gave a temple builder the "spine" and a tailor the "loom".
ART_WORDS = {
    "temple": "temple|stone carv|shilp", "barbell": "gym|barbell|strength|fitness", "bakery": "baker|cake|patisser|pastr|bread",
    "rocket": "robotic|coding|rocket|science club", "scales": "law|advocate|legal|notar", "tooth": "dental|dentist|teeth|braces",
    "tiffin": "tiffin|thali|restaurant|cloud kitchen", "bowl": "bowl|noodle|ramen|salad", "plants": "nursery|plant|garden|florist", "pets": "veterinar|dogs|cats|pet ",
    "tea": "tea stall|chai|cafe|coffee", "books": "tutor|exam|school", "loom": "saree|weav|handloom|stole", "tools": "plumb|electrical|carpent|repairs for homes",
    "lotus": "yoga|meditat|\\bspa\\b", "screens": "app\\b|software|online tool", "studio": "design studio|brand identit|architecture studio", "produce": "grocer|vegetable|farm-fresh|millet",
    "scooter": "motorbike|motorcycle|scooter", "ledger": "accountan|tax|bookkeep|audit|invoic", "camera": "photograph|videograph",
    "sewing": "tailor|alteration|boutique|blouse", "haveli": "hotel|homestay|resort|rooms|guest room|haveli", "spine": "physio|back pain|chiroprac",
    # "clinic", "house" and "car" alone are left out: a dental clinic, a guest house and a carpenter are other trades
    "bicycle": "bicycle|e-bike|cycle repair|cycles\\b|cycling", "car": "cars?\\b|automobile|garage\\b|driving (?:school|lesson)",
    "salon": "salon|barber|hair|beauty|bridal make|mehndi", "furniture": "furniture|sofa|mattress|upholster|interior decorat",
    "jewellery": "jewel|goldsmith|necklace|bangle", "clinic": "doctor|hospital|pharmac|medicine|general physician",
    "house": "construction|real estate|house (?:build|paint)|builds? (?:houses|homes)|roofing", "music": "music|guitar|tabla|singing|piano|harmonium"}


def fitting_art(spec: DesignSpec, brief: BrandBrief) -> DesignSpec:
    """The drawing the brief names most often; the model's own pick when the brief names none or it ties for first.
    "none" stays: the model may decide that no drawing fits."""
    hits = {art: len(set(re.findall(rf"\b(?:{words})", brief.business_summary.lower()))) for art, words in ART_WORDS.items()}
    best = max(hits, key=lambda art: (hits[art], art == spec.artwork))
    return spec.model_copy(update={"artwork": best}) if hits[best] and spec.artwork != "none" else spec


def compose(spec: DesignSpec, photo: bool = False) -> DesignSpec:
    """The first proposal's layout follows the kind of business; the model alone gave 14 of 25 pages the same order.
    photo: the owner has one, and it looks best across the whole top with the headline over it."""
    if spec.artwork not in COMPOSITIONS:
        return spec
    hero, background, services, order = COMPOSITIONS[spec.artwork]
    hero = "hero-centered" if photo else hero
    def place(s):
        kind = s.kind.split("-")[0]
        return -1 if kind == "hero" else order.index(kind) if kind in order else len(order) + (kind == "footer")
    kinds = {"hero": hero, "services": services}
    sections = [s.model_copy(update={"kind": kinds.get(s.kind.split("-")[0], s.kind)}) for s in sorted(spec.sections, key=place)]
    return spec.model_copy(update={"sections": sections, "hero_background": spec.hero_background if spec.hero_background == "brand" else background})


def other_layouts(spec: DesignSpec, photo: bool = False) -> list[DesignSpec]:
    """The same sections as two other pages: each with its own top, way of showing services and order."""
    kinds = [s.kind for s in spec.sections]
    wide = COMPOSITIONS.get(spec.artwork, ("",))[0] == "hero-centered"
    many = any(s.kind.startswith("services") and len(s.items) > 2 for s in spec.sections)
    heroes = [h for h in ("hero-editorial", "hero-split", "hero-centered") if h not in kinds]
    services = [k for k in ("services-rows", "services-mosaic", "services-menu", "services-grid", "services-list")
                if k not in kinds and (many or k not in ("services-mosaic", "services-grid"))]
    backgrounds = [b for b in ("tint", "dark", "plain") if b != spec.hero_background] if spec.hero_background != "brand" else ["brand"] * 2
    top, middle, end = spec.sections[:1], [s for s in spec.sections[1:] if s.kind not in ("contact", "footer")], [s for s in spec.sections if s.kind in ("contact", "footer")]
    out = []
    for n, (hero, offers, background) in enumerate(zip(heroes, services, backgrounds, strict=False), 1):
        turn = n % len(middle)
        new = {"hero": hero, "services": offers}
        sections = [s.model_copy(update={"kind": new.get(s.kind.split("-")[0], s.kind)}) for s in [*top, *middle[turn:], *middle[:turn], *end]]
        # a square drawing would fill the whole screen under a centred top
        art = spec.artwork if photo or wide or hero != "hero-centered" else "none"
        out.append(spec.model_copy(update={"sections": sections, "hero_background": background, "artwork": art, "effects": []}))
    return out


def repair_contrast(spec: DesignSpec) -> DesignSpec:
    """Small models can't do WCAG maths: nudge ink, primary and muted until the checks below pass."""
    p = spec.style.palette
    p = p.model_copy(update={"ink": _fit(p.ink, p.surface, 4.5)})
    shade = tint(p.model_copy(update={"primary": p.ink}))  # small headings in the primary colour also stand on the soft grey
    fixed = p.model_copy(update={"primary": fit_primary(p.primary, p.surface, shade),
                                 "muted": _fit(p.muted, p.surface, 3)})
    return spec.model_copy(update={"style": spec.style.model_copy(update={"palette": fixed})})


def repair_structure(spec: DesignSpec) -> DesignSpec:
    """Small models keep adding a second hero/services section even when told not to: keep the first of each.
    A services grid with fewer than 3 offerings becomes a list (a 1-2 card grid looks broken)."""
    kept, seen = [], set()
    for s in spec.sections:
        group = s.kind.split("-")[0] if s.kind.startswith(("hero", "services")) else s.kind
        if group not in seen:
            seen.add(group)
            if s.kind in ("services-grid", "services-mosaic") and len(s.items) < 3:
                s = s.model_copy(update={"kind": "services-list"})
            kept.append(s)
    return spec.model_copy(update={"sections": kept})


def brief_phrases(brief: BrandBrief) -> list[str]:
    """Every run of 1-4 words in the business summary that could name an offering, verbatim."""
    small = {"a", "an", "and", "or", "the", "of", "for", "with", "in", "on", "at", "to", "by", "from", "its", "your"}
    out = []
    for part in re.split(r"[,;:.()]", brief.business_summary):
        w = part.split()
        out += [" ".join(w[i:i + n]) for n in range(1, 5) for i in range(len(w) - n + 1)
                if w[i].lower() not in small and w[i + n - 1].lower() not in small]
    return [x for x in dict.fromkeys(out) if len(x) > 2]


def highlight_phrases(brief: BrandBrief) -> list[str]:
    """Whole phrases of 2-7 words (a hyphen counts as a gap) from the summary, cut only where a phrase can end:
    "Two-partner law practice", never "app for small construction" out of "... construction contractors"."""
    link = {"a", "an", "and", "or", "the", "of", "for", "with", "in", "on", "at", "to", "by", "from"}
    out = []
    for part in re.split(r"[,;:.()]", brief.business_summary):
        w = part.split()
        out += [t for n in range(1, 8) for i in range(len(w) - n + 1)
                if len(re.split(r"[\s-]+", t := " ".join(w[i:i + n]))) > 1
                and not {"you", "them", "they", "it"} & {x.lower() for x in w[i:i + n]}  # points at words that were cut off
                and w[i].lower() not in {"a", "an", "and", "or", "the", "of"} and w[i + n - 1].lower() not in link | {"each", "every"}
                and (i == 0 or w[i - 1].lower() in link or w[i].lower() in link)
                and (n < 7 or i + n == len(w))  # that long only when it runs to the end of its clause
                and (i + n == len(w) or w[i + n].lower() in link or w[i + n].endswith("ing") and w[i + n].lower() not in ("morning", "evening"))]
    return list(dict.fromkeys(out))


_WORDS = {w: n for n, w in enumerate(["two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"], 2)}
_FIGURE = re.compile(r"(?<![\w/.,₹$€£-])((?:over |more than )?)(\d{1,3}(?:,\d{2,3})+|\d{1,6}|" + "|".join(_WORDS) + r")(?= ([^,;:.()]+))", re.IGNORECASE)


def figures(brief: BrandBrief) -> list[Item]:
    """The brief's own countable facts for the numbers strip: "Over 51 projects completed for ..." -> 51+, projects completed.
    Years, ages, ranges, prices and times are left out: they have no noun right behind them."""
    out, stop = [], {"a", "an", "and", "or", "the", "for", "with", "in", "on", "at", "to", "by", "per", "am", "pm", "across", "including"}
    for m in _FIGURE.finditer(brief.business_summary):
        words = []
        for w in m[3].split():
            if w.lower() in stop or len(words) == 4:
                if w.lower() == "by" and words and words[-1].endswith("ed"):
                    words.pop()  # "five machines owned by the firm"
                break
            words.append(w)
        if words and words[-1].lower() in ("of", "from"):
            words.pop()
        near = re.search(r"(?:nearly|almost|about|around|up to|under|less than|since|aged?|ages)\s*$", brief.business_summary[:m.start()], re.IGNORECASE)
        if words and not near and not re.match(r"(19|20)\d\d$", m[2]):
            value = str(_WORDS.get(m[2].lower(), m[2])) + ("+" if m[1] else "")
            out.append(Item(source=f"{m[1]}{m[2]} {' '.join(words)}", title=value, detail=" ".join(words)))
    return out[:4]


# every generated site has these; a small model picked Space Grotesk for 9 of 25 headings,
# and without it Space Mono, also for food and a clinic
OVERUSED = {"Space Grotesk", "Space Mono", "Playfair Display", "Inter", "Poppins", "Montserrat", "Roboto", "Open Sans", "DM Sans", "Lato"}
NOT_FOR_TEXT = re.compile(r"\b(Mono|Code|Display|Stencil|DM Serif Text|Oswald|Condensed)\b")


def answer_schema(brief: BrandBrief, bold: bool = False, first: bool = False) -> dict:
    """The JSON schema the model must answer in, narrowed to what the checks accept: quotes that are in the
    brief, fonts that exist, and items in exactly the sections that show them. The decoder can't break these, so
    none costs a re-ask."""
    schema = DesignSpec.model_json_schema()
    if not bold:
        schema["properties"]["hero_background"]["enum"] = ["tint", "plain", "dark"]
    if phrases := brief_phrases(brief):
        schema["$defs"]["Item"]["properties"]["source"]["enum"] = phrases
    if fonts := sorted(google_fonts()):
        for role in ("heading", "body"):  # first: the owner may still ask for any of them in a revision
            fits = [f for f in fonts if not first or (f not in OVERUSED if role == "heading" else not NOT_FOR_TEXT.search(f))]
            schema["$defs"]["Typography"]["properties"][role]["enum"] = fits
    section, item = schema["$defs"]["Section"]["properties"], {"$ref": "#/$defs/Item"}

    def variant(kinds, **items):
        props = {"kind": {"type": "string", "enum": kinds}, "headline": section["headline"], "body": {"type": "string"}, **items}
        return {"type": "object", "properties": props, "required": list(props)}
    plain = [k for k in section["kind"]["enum"] if k != "highlights" and not k.startswith("services")
             and (k != "numbers" or len(figures(brief)) > 1)]
    schema["properties"]["sections"]["maxItems"] = 8  # the ninth place is for a section that code adds
    schema["properties"]["sections"]["items"] = {"anyOf": [
        variant(plain),
        variant(["services-list", "services-rows", "services-menu"], items={"type": "array", "items": item, "minItems": 2, "maxItems": 6}),
        variant(["services-grid", "services-mosaic"], items={"type": "array", "items": item, "minItems": 3, "maxItems": 6})]}
    if quotes := highlight_phrases(brief):  # a quote and an icon, no free text: see repair_items
        quote = {"type": "object", "required": ["source", "icon"], "properties": {
            "source": {"type": "string", "enum": quotes}, "icon": schema["$defs"]["Item"]["properties"]["icon"]}}
        props = {"kind": {"type": "string", "enum": ["highlights"]},
                 "headline": {"type": "string", "enum": ["Why choose us"]},
                 "items": {"type": "array", "items": quote, "minItems": 2, "maxItems": 3}}
        schema["properties"]["sections"]["items"]["anyOf"].append(
            {"type": "object", "properties": props, "required": list(props)})
    return schema


def _content(text: str) -> set[str]:
    return set(re.findall(r"[^\W\d_]{4,}", text.lower())) - _STOP


# The picture for an offering when its name settles it; a small model gave a scooter "users" and back pain a "spool".
# First match wins, tried on the start of each word.
OTHER_ICONS = {  # for a second and third card of the same kind
    "motorbike": ("key", "map-pin"), "bike": ("wrench", "key", "map-pin"), "music": ("mic", "graduation-cap"), "scissors": ("sparkles", "star"), "car": ("wrench", "key"), "spool": ("gem", "heart", "sparkles"), "soup": ("utensils", "salad"), "cooking-pot": ("utensils", "soup"),
    "wheat": ("croissant", "utensils"), "cake": ("gift", "cupcake"), "shirt": ("briefcase", "scissors"), "flower-2": ("heart", "sun", "leaf"),
    "activity": ("heart-pulse", "stethoscope"), "dumbbell": ("heart-pulse", "clock"), "sparkles": ("star", "heart"), "leaf": ("sprout", "sun"),
    "droplets": ("sparkles", "wrench"), "file-text": ("clipboard-list", "pencil"), "shield-check": ("heart", "star"), "camera": ("heart", "video")}


def distinct_icons(items: list[Item]) -> list[Item]:
    """No picture twice in one section."""
    out, used = [], set()
    for i in items:
        spare = (*OTHER_ICONS.get(i.icon, ()), "star", "heart", "sparkles", "check", "gem", "sun")
        icon = i.icon if i.icon not in used else next((x for x in spare if x not in used and x not in {o.icon for o in items}), i.icon)
        used.add(icon)
        out.append(i.model_copy(update={"icon": icon}))
    return out


ICON_FOR = [(re.compile(rf"\b(?:{words})", re.IGNORECASE), icon) for words, icon in (
    ("helmet", "shield-check"), ("[\\w ]*\\bhours", "clock"), ("beginner", "graduation-cap"), ("build your own", "puzzle"), ("day and week|weekly|monthly", "calendar-days"),
    ("[\\w ]*\\bvisits?\\b", "map-pin"), ("compost", "recycle"), ("sites\\b", "map-pin"), ("delivery", "motorbike"), ("bicycle|e-bike|cycles?\\b|cycling", "bike"), ("guitar|tabla|music|singing|piano", "music"), ("hair|beard", "scissors"), ("jewel|necklace|rings?\\b|bangle|earring", "gem"), ("sofa|furniture", "sofa"), ("cars?\\b", "car"), ("scooter|motorbike|motorcycle", "motorbike"), ("barbell|gym|strength", "dumbbell"), ("album|book(?!k|ed|ing)", "book-open"),
    ("photo|wedding photo|portrait", "camera"), ("back pain|joint|spine", "bone"), ("rehab|sports inj", "activity"),
    ("surger", "stethoscope"), ("vaccin", "shield-check"), ("groom|alteration", "scissors"), ("check-?up|exam", "clipboard-check"),
    ("filling", "shield-check"), ("cleaning", "droplets"), ("teeth|tooth|dent|whiten|braces", "sparkles"), ("yoga|breath|meditat", "flower-2"), ("saree|stole|fabric|weav|blouse", "spool"),
    ("shirt|suit", "shirt"), ("sourdough|bread|khari|millet", "wheat"), ("cake", "cake"), ("nankhatai|biscuit|cookie", "cupcake"), ("chai|tea\\b|coffee", "coffee"),
    ("bun\\b|pastr|croissant", "croissant"), ("bowl|soup", "soup"), ("thali|meal|tiffin|cook", "cooking-pot"), ("chemist|science", "flask-conical"),
    ("robot|rocket", "rocket"), ("mountain\\b(?! bik)", "mountain"), ("temples?\\b[\\w ]*\\b(?:design|architect|construct|build)", "landmark"), ("carv|carpent", "hammer"), ("cnc|machin", "wrench"), ("plumb|oil", "droplets"), ("electric", "zap"),
    ("honey", "flower-2"), ("vegetable|plant", "leaf"), ("wedding", "heart"), ("birthday", "gift"), ("home|house|haveli", "house"))]


def fitting_icon(item: Item) -> Item:
    icon = next((icon for text in (item.title, item.source) for words, icon in ICON_FOR if words.search(text)), item.icon)
    return item.model_copy(update={"icon": icon})


# words for the people a business serves or how, which the model lists as if they were on sale
_NOT_SOLD = re.compile(r"(tourist|freelancer|agenc|business|individual|worker|startup|contractor|batche|office|home|kid|visitor|studio|shop|clinic|store)\w*$", re.IGNORECASE)


def repair_items(spec: DesignSpec, brief: BrandBrief) -> DesignSpec:
    """Offerings live only in the services section, qualities in highlights, and each must quote the brief: an item whose `source`
    isn't in the brief is an invented service and is dropped (design_problems re-asks if too few are left).
    Highlights say why to choose the business, where a small model makes claims up ("safe for pets", "never frozen"),
    so they show the brief's words and nothing else."""
    def flat(t):
        return " ".join(t.lower().split())
    known = flat(f"{brief.business_summary} {brief.contact_details or ''}")
    def quoted(s):
        items = [i for i in s.items if len(flat(i.source)) > 2 and flat(i.source) in known]
        titles, sources = [flat(i.title) for i in items], [flat(i.source) for i in items]
        return [i.model_copy(update={"title": f"{i.source[:1].upper()}{i.source[1:]} {i.title.lower()}"}) if titles.count(flat(i.title)) > 1 and len(i.source.split()) == 1
                else i.model_copy(update={"source": i.title}) if sources.count(flat(i.source)) > 1 and flat(i.title) in known  # one long quote for every card
                else i for i in items]
    def offerings(s):  # the business itself is not one of its services
        items = quoted(s)
        real = [i for i in items if flat(i.title) != flat(brief.company_name) and not _NOT_SOLD.search(i.source)]
        return real if len(real) > 1 else items
    def own(s):  # the owner's list as written; the model only chose the icons
        words = [(_content(f"{i.source} {i.title}"), i.icon) for i in s.items]
        return [Item(source=x.name, title=x.name, detail=x.detail, icon=next((icon for w, icon in words if w & _content(x.name)), "check"))
                for x in brief.services]
    offered_by = own if brief.services else offerings
    services = [i for s in spec.sections if s.kind.startswith("services") for i in offered_by(s)]
    numbers = figures(brief)
    taken = [flat(x) for i in services for x in (i.source, i.title)]
    if any(s.kind == "numbers" for s in spec.sections):
        taken += [flat(i.source) for i in numbers]
    offered = [_content(f"{i.source} {i.title}") for i in services]
    out = []
    for s in spec.sections:
        items = offered_by(s) if s.kind.startswith("services") else []
        if s.kind == "numbers":  # filled by code, never by the model
            if len(numbers) < 2:
                continue
            items, s = numbers, s.model_copy(update={"headline": "In numbers", "body": ""})
        if s.kind == "highlights":  # optional section: dropped rather than re-asked when too little is left
            seen = list(taken)
            for i in quoted(s):
                q = flat(i.source)
                if len(re.split(r"[\s-]+", q)) > 1 and not any(q in t or t in q for t in seen) \
                        and not any(2 * len(_content(q) & o) >= len(_content(q)) for o in offered):  # half its words name a service
                    seen.append(q)
                    items.append(i.model_copy(update={"title": i.source[0].upper() + i.source[1:], "detail": ""}))
            if len(items) < 2:
                continue
            s = s.model_copy(update={"headline": "Why choose us", "body": ""})
        out.append(s.model_copy(update={"items": items if s.kind == "numbers" else distinct_icons([fitting_icon(i) for i in items])}))
    return spec.model_copy(update={"sections": out})


BANNED = r"\b(AI|templates?|generic|clich\w*|stock|gradients?|sterile)\b"


def readable_body(spec: DesignSpec) -> DesignSpec:
    """Typewriter fonts are for headings at most: whole sentences in one read badly."""
    t = spec.style.typography
    if not re.search(r"\b(Mono|Code)\b", t.body):
        return spec
    body = t.heading if not re.search(r"\b(Mono|Code)\b", t.heading) else "IBM Plex Sans"
    return spec.model_copy(update={"style": spec.style.model_copy(update={"typography": t.model_copy(update={"body": body})})})


def repair_wording(spec: DesignSpec, brief: BrandBrief | None) -> DesignSpec:
    """Wording checks a small model keeps failing on retry (benchmark: 2/18 designs crashed on them):
    drop rationale sentences that talk about what the design avoids; give a too-short contact section a
    sentence built only from brief facts. Anything that can't be repaired is still re-asked."""
    sentences = SENTENCE_END.split(spec.rationale.strip())
    kept = [x for x in sentences if not re.search(BANNED, x, re.IGNORECASE)]
    update = {"rationale": " ".join(kept)} if kept and len(kept) < len(sentences) else {}
    if brief is not None:
        sections = [s.model_copy(update={"body": f"{s.body} Get in touch with {brief.company_name} to ask about anything.".strip()})
                    if s.kind == "contact" and len(s.body.split()) < 8 else s for s in spec.sections]
        # the quotes are printed below that headline: a quote used as the headline shows twice, and would be translated
        words = [set(re.findall(r"\w+", q.lower())) for q in brief.testimonials]
        sections = [s.model_copy(update={"headline": "What customers say"}) if s.kind == "testimonial"
                    and any(len(h := set(re.findall(r"\w+", s.headline.lower()))) > 2 and h <= q for q in words) else s for s in sections]
        update["sections"] = sections
    return spec.model_copy(update=update)


def _insert(spec: DesignSpec, at: int, section: Section) -> DesignSpec:
    return spec.model_copy(update={"sections": [*spec.sections[:at], section, *spec.sections[at:]]})


def repair(spec: DesignSpec, brief: BrandBrief | None = None, add: bool = True, bold: bool = False) -> DesignSpec:
    """add: bring in the sections the owner's material calls for, and the calm default colours. Off for a revision, where the
    owner may have asked them away. bold: the owner asked for large areas of brand colour."""
    if brief is not None:
        if not bold and spec.hero_background == "brand":
            spec = spec.model_copy(update={"hero_background": "tint"})
        if not bold and add:
            spec = calm(spec)
        kinds = [s.kind for s in spec.sections]
        if add and len(brief.media_paths) > 1 and "gallery" not in kinds:  # never leave the owner's photos out
            at = kinds.index("contact") if "contact" in kinds else len(kinds)
            spec = _insert(spec, at, Section(kind="gallery", headline="See our work"))
        if add and brief.testimonials and "testimonial" not in kinds:  # nor a real customer's words
            spec = _insert(spec, kinds.index("contact") if "contact" in kinds else len(kinds), Section(kind="testimonial", headline="What customers say"))
            kinds = [s.kind for s in spec.sections]
        if add and brief.about:  # as written, whatever the model made of it
            spec = spec.model_copy(update={"sections": [s.model_copy(update={"body": brief.about}) if s.kind == "about" else s for s in spec.sections]})
            if "about" not in kinds:
                spec = _insert(spec, 1, Section(kind="about", headline="About us", body=brief.about))
            kinds = [s.kind for s in spec.sections]
        if add and "about" not in kinds and len(brief.business_summary.split()) >= 8:  # in the owner's words; ground() divides them with the hero
            spec = _insert(spec, 1, Section(kind="about", headline="About us", body=brief.business_summary))
            kinds = [s.kind for s in spec.sections]
        if add and len(figures(brief)) > 1 and "numbers" not in kinds:
            spec = _insert(spec, kinds.index("about") + 1 if "about" in kinds else 1, Section(kind="numbers", headline="In numbers"))
        if add:
            spec = fitting_art(readable_body(spec), brief)
            if any(x.detail for x in brief.services):  # the owner's sentences are on the cards; an intro only told them again
                spec = spec.model_copy(update={"sections": [s.model_copy(update={"body": ""}) if s.kind.startswith("services") else s for s in spec.sections]})
            spec = compose(spec, bool(brief.media_paths))
        spec = repair_items(spec, brief)
    spec = repair_wording(repair_structure(repair_contrast(spec)), brief)
    if brief is not None:  # effects are optional: one without a brand reason is dropped, not worth failing the design
        spec = spec.model_copy(update={"effects": [e for e in spec.effects if _about_brand(e, brief)]})
    return spec


@cache
def google_fonts() -> frozenset[str]:
    """config/google_fonts.txt (curated); empty if the file is missing, which turns the check off."""
    path = Path(__file__).resolve().parents[3] / "config" / "google_fonts.txt"
    if not path.exists():
        return frozenset()
    return frozenset(x.strip() for x in path.read_text(encoding="utf-8").splitlines()
                     if x.strip() and not x.startswith("#"))


def _font_problems(t: Typography) -> list[str]:
    known, out = google_fonts(), []
    for role, family in (("heading", t.heading), ("body", t.body)):
        if known and family not in known:
            near = difflib.get_close_matches(family, known, n=3, cutoff=0.6)
            out.append(f"{role} font '{family}' is not a Google Fonts family we can load"
                       + (f"; did you mean {' or '.join(near)}?" if near else "; pick a real Google Fonts family"))
    return out


NEEDS_BODY = ("hero", "about", "contact")  # services stand on their cards; testimonial renders only the brief's quotes


def design_problems(spec: DesignSpec, brief: BrandBrief | None = None) -> list[str]:
    """Deterministic checks a proposal must pass before a human sees it."""
    p, kinds, out = spec.style.palette, [s.kind for s in spec.sections], []
    if (c := contrast(p.ink, p.surface)) < 4.5:
        out.append(f"ink on surface contrast is {c:.1f}, needs at least 4.5")
    if (c := contrast(p.surface, p.primary)) < 4.5:
        out.append(f"surface-coloured button text on primary contrast is {c:.1f}, needs at least 4.5 (darken primary)")
    if (c := contrast(p.muted, p.surface)) < 3:
        out.append(f"muted on surface contrast is {c:.1f}, needs at least 3")
    if len(kinds) < 4:
        out.append(f"only {len(kinds)} distinct sections; use at least 4")
    if not kinds[0].startswith("hero"):
        out.append("first section must be a hero")
    if sum(k.startswith("hero") for k in kinds) > 1:
        out.append("only one hero section allowed")
    if sum(k.startswith("services") for k in kinds) > 1:
        out.append("use only one services section (grid or list, not both)")
    if len(set(kinds)) != len(kinds):
        out.append("each section kind may appear only once")
    if not any(k.startswith("services") for k in kinds):
        out.append("a services-grid or services-list section is required; the offerings (`items`) belong there")
    if "contact" not in kinds:
        out.append("a contact section is required")
    if kinds[-1] != "footer":
        out.append("last section must be the footer")
    for s in spec.sections:
        if s.kind.startswith("services") and len([i for i in s.items if i.title.strip()]) < 2:
            out.append(f"{s.kind} needs `items`: one per offering the brief names (2-6), each with `source` copied exactly from the "
                       "business summary; never add a service the brief does not name")
        if s.kind.startswith("services") and not (brief and brief.services) and any(len(i.detail.split()) < 4 for i in s.items):
            out.append(f"every one of the {s.kind} items needs a `detail`: one sentence using only facts from the brief")
        if s.kind.startswith(NEEDS_BODY) and s.body != (brief and brief.about) and len(s.body.split()) < 8:
            out.append(f"{s.kind} needs real body copy (at least one full sentence)")
    out += _font_problems(spec.style.typography)
    if m := re.search(BANNED, spec.rationale, re.IGNORECASE):
        out.append(f"rationale mentions '{m.group(0)}': say what the design does for this business, not what it avoids")
    if brief is not None:
        out += _invented_facts(spec, brief)
        out += _effect_problems(spec, brief)
    return out


_STOP = {"with", "that", "this", "from", "their", "they", "your", "have", "into", "also", "more", "very"}


def _about_brand(effect: Effect, brief: BrandBrief) -> bool:
    """The reason shares at least one real word with the brief."""
    def words(t):
        return set(re.findall(r"[a-z]{4,}", t.lower())) - _STOP
    return bool(words(effect.reason) & words(f"{brief.company_name} {brief.business_summary} {brief.theme} {brief.location}"))


def _effect_problems(spec: DesignSpec, brief: BrandBrief) -> list[str]:
    """Effects are never a default: at most one, with real assets, for a reason about this brand."""
    out = []
    if len(spec.effects) > 1:
        out.append("use at most one effect (or none)")
    for e in spec.effects:
        if e.name == "parallax-hero" and not brief.media_paths:
            out.append("parallax-hero needs the owner's photos and none were supplied; remove the effect")
        if not _about_brand(e, brief):
            out.append(f"{e.name} reason must say how it serves this business (its products, customers or place), "
                       "or remove the effect")
    return out


def _invented_facts(spec: DesignSpec, brief: BrandBrief) -> list[str]:
    """Copy may not contain facts the owner didn't give: photos, reviews, numbers."""
    out, kinds = [], [s.kind for s in spec.sections]
    if "gallery" in kinds and not (brief.media_paths or brief.old_site_url):
        out.append("no gallery: the business has supplied no photos")
    if "testimonial" in kinds and not brief.testimonials:
        out.append("no testimonial section: the business has supplied no real customer quotes; never invent reviews")
    known = re.sub(r"\D", "", brief.model_dump_json(exclude={"error_dsn", "projects", "catalogue", "register_of_work", "enquiry_email", "enquiry_whatsapp", "enquiry_questions"}))
    known += "".join(f" {re.sub(r'[^0-9]', '', i.title)}" for i in figures(brief))  # "ten acres" in the brief is 10 on the page
    copy = " ".join(f"{s.headline} {s.body} {' '.join(f'{i.title} {i.detail}' for i in s.items)}" for s in spec.sections)
    for num in set(re.findall(r"\d[\d\s-]*\d", copy)):
        if re.sub(r"\D", "", num) not in known:
            out.append(f"'{num.strip()}' is not in the brief; never invent phone numbers, addresses, prices, hours or dates")
    if re.search(r"X{3,}|\[(phone|address|email)\]", copy, re.IGNORECASE):
        out.append("remove placeholder contact details; write copy that does not need them")
    return out
