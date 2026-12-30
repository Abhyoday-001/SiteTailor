"""Client changes: the model chooses from a fixed list, code carries them out on the page's own data.

A 9B model edits code correctly in about 4 of 10 tries and never builds a new feature, but it can name what is asked.
What the list cannot do falls back to search/replace edits (supervisor + code_builder)."""
import json
import re
from pathlib import Path
from typing import get_args

from pydantic import BaseModel, Field, ValidationError

from sitetailor.assets.ui_primitives import CATALOG
from sitetailor.graph.nodes.assembler import ANCHORS, button_on_dark
from sitetailor.graph.nodes.code_builder import EditError, build_edits, restore
from sitetailor.graph.nodes.supervisor import plan_scope
from sitetailor.schemas.change import FEATURES, LOOKS, ChangePlan, Other
from sitetailor.schemas.claims import PLAIN_STEMS, WORD, stem, unsupported
from sitetailor.schemas.design_spec import fit_primary, is_light
from sitetailor.schemas.translation import LANGUAGES

INDEX = "src/pages/index.astro"
THEME, ICON = "src/styles/theme.css", "public/favicon.svg"
TAG = re.compile(r"^  <(\w+)( slot=\"footer\")? (.*) />$")
KEYS = {component: kind.split("-")[0] for kind, (component, *_) in CATALOG.items()} | {"ParallaxHero": "hero", "Steps": "steps", "Projects": "projects", "Catalogue": "catalogue", "Enquiry": "enquiry", "Register": "register"}
FACTS = ("numbers", "testimonial")  # the brief's own figures and quotes: a change request does not rewrite them

WHAT = {"hero": "the top of the page: main headline, sentence under it, main button, top photo", "numbers": "the strip with big figures",
        "about": "the About text", "services": "what the business offers", "highlights": "why choose us", "testimonial": "customer quotes",
        "gallery": "the photos", "steps": "the numbered steps", "projects": "the finished projects", "catalogue": "the menu, catalogue or price list: all items with their prices", "register": "the long table of all work ever done", "enquiry": "the form in which visitors write an enquiry", "contact": "address, phone and other contact details", "footer": "the last line of the page"}
# what the model picks from first, in the words of an owner; the names are those of the change schema
KINDS = {
    "change look": "something in one section should look different: letters larger or smaller, colour or background darker or lighter, more or less empty space, centred, photos on one side, number of photo columns",
    "change the main colour": "the buttons, icons and small details, or the whole site, should get another colour, such as blue instead of green",
    "move section": "something should come earlier or later on the page, or before, after or next to something else",
    "remove section": "a whole section should go away",
    "switch feature": "the menu stays visible or lies over the top photo; photos show their names, open large, or are swiped on phones",
    "photo beside the About text": "the About section gets a photo",
    "add second button at the top": "one more button beside the main one",
    "add section with numbered steps": "a new section that shows how the work goes, step by step",
    "change a price": "one item on the list costs something else now",
    "take an item off the list": "one single item is no longer sold and should go; the rest of the list stays",
    "change words": "the owner says which new words a text, title or button must show",
    "none of these": "anything else, such as round corners, underlining, shadows, other fonts or the words in the menu",
}

SYSTEM_KIND = """A website owner asks for a change on their page. Say which kinds of change the request needs. Most requests need exactly one.
"change words" is only for requests that contain the new words. Answer only with JSON matching the schema."""

SYSTEM = """You turn a website owner's request into changes from a fixed list; a program carries them out.
Do exactly what is asked, and nothing that is not asked. Copy words the owner gives exactly.
When the owner wants something "after" or "under" a section, place it directly after that section. Answer only with JSON matching the schema."""


class Refused(EditError):
    """The change is understood and not allowed: no other way may be tried."""


def _prop(line: str, name: str):
    """(value, start, end) of a `name={json}`, `name="text"` or bare `name` prop in a tag line; None when absent."""
    i, d = line.index("<"), json.JSONDecoder()
    i = line.index(" ", i)
    while m := re.compile(r'\s+(\w+)(=\{|="|(?=[\s/]))').match(line, i):
        if m[2] == "={":
            value, end = d.raw_decode(line, m.end())
            end += 1
        elif m[2] == '="':
            end = line.index('"', m.end()) + 1
            value = line[m.end():end - 1]
        else:
            value, end = True, m.end()
        if m[1] == name:
            return value, m.start(), end
        i = end
    return None


def get(line: str, name: str, default=None):
    found = _prop(line, name)
    return found[0] if found else default


def put(line: str, name: str, value) -> str:
    """Set a prop; False or None removes it."""
    found = _prop(line, name)
    new = "" if value is None or value is False else f" {name}" if value is True else f" {name}={{{json.dumps(value, ensure_ascii=False)}}}"
    if found:
        return line[:found[1]] + new + line[found[2]:]
    end = line.rindex(" />") if line.endswith(" />") else line.rindex(">")
    return line[:end] + new + line[end:]


class Page:
    """The generated page: its section lines by name. Lines that no longer look generated are left alone."""

    def __init__(self, text: str):
        self.lines = text.split("\n")

    def at(self, key: str) -> int:
        return next(n for n, x in enumerate(self.lines) if (m := TAG.match(x)) and KEYS.get(m[1]) == key)

    def keys(self) -> list[str]:
        return [KEYS[m[1]] for x in self.lines if (m := TAG.match(x)) and m[1] in KEYS]

    def edit(self, key: str, name: str, value) -> None:
        n = self.at(key)
        self.lines[n] = put(self.lines[n], name, value)

    def layout(self, name: str, value) -> None:
        n = next(n for n, x in enumerate(self.lines) if x.startswith("<Layout"))
        self.lines[n] = put(self.lines[n], name, value)

    def component(self, key: str) -> str:
        return TAG.match(self.lines[self.at(key)])[1]

    def texts(self) -> dict[str, str]:
        out = {}
        for k in self.keys():
            x = self.lines[self.at(k)]
            if k in FACTS:
                continue
            out |= {f"{k}.headline": get(x, "headline", ""), f"{k}.text": get(x, "body", "")}
            if k == "hero":
                out["hero.button"] = get(x, "cta", "Get in touch")
                if second := get(x, "second"):
                    out["hero.second button"] = second["text"]
            for n, i in enumerate(get(x, "items", []), 1):
                out[f"{k}.{n}.title"] = i["title"]
                if k != "highlights":
                    out[f"{k}.{n}.detail"] = i.get("detail", "")
        return out

    def set_text(self, key: str, new: str) -> None:
        section, *n, field = key.split(".")
        x = self.lines[self.at(section)]
        if n:
            items = get(x, "items")
            old, items[int(n[0]) - 1][field] = items[int(n[0]) - 1][field], new
            self.edit(section, "items", items)
            if field == "title" and "hero" in self.keys() and (offers := get(self.lines[self.at("hero")], "services")):  # the same names, listed at the top
                self.edit("hero", "services", [o | {"title": new} if o["title"] == old else o for o in offers])
        elif field == "second button":
            self.edit("hero", "second", get(x, "second") | {"text": new})
        else:
            self.edit(section, {"text": "body", "button": "cta"}.get(field, field), new)

    def place(self, line: str, where: str, other: str) -> None:
        self.lines.insert(self.at(other) + (where == "directly after"), line)

    def tidy(self) -> str:
        """After sections came, went or moved: menu links in page order, backgrounds alternating again, imports that are used."""
        keys = self.keys()
        ids = {k.split("-")[0]: a for k, a in ANCHORS.items()}
        self.layout("sections", [ids[k] for k in keys if k in ids])
        middle = [k for k in keys if k not in ("hero", "footer") and not get(self.lines[self.at(k)], "dark")]
        tinted = get(self.lines[self.at("hero")], "background") == "plain" if "hero" in keys else False
        for n, k in enumerate(middle):
            self.edit(k, "tinted", bool((n + tinted) % 2))
        used = {m[1] for x in self.lines if (m := TAG.match(x))}
        self.lines = [x for x in self.lines if not ((m := re.match(r"import (\w+) from \"\.\./components/", x)) and m[1] in KEYS and m[1] not in used)]
        have = {m[1] for x in self.lines if (m := re.match(r"import (\w+) from", x))}
        first = next(n for n, x in enumerate(self.lines) if x.startswith("import Layout"))
        self.lines[first + 1:first + 1] = [f'import {c} from "../components/{c}.astro";' for c in sorted(used - have)]
        return "\n".join(self.lines)


STEP = {"larger heading": ("heading", 1), "smaller heading": ("heading", -1), "larger text": ("text", 1), "smaller text": ("text", -1),
        "more space between the items": ("gap", 1), "less space between the items": ("gap", -1),
        "more empty space above and below": ("pad", 1), "less empty space above and below": ("pad", -1)}
SET = {"heading centred": ("align", "center"), "heading on the left": ("align", "left"), "text centred": ("text_align", "center"),
       "dark background": ("scheme", "dark"), "light background": ("scheme", "light"), "grey background": ("scheme", "grey"), "brand colour background": ("scheme", "brand"),
       "photos all on the left": ("side", "left"), "photos all on the right": ("side", "right"), **{f"{n} column{'s' * (n > 1)}": ("columns", n) for n in range(1, 5)}}


def looks_css(looks: dict[str, dict], theme: str) -> str:
    """CSS for the looks asked for so far. Only theme values, and only colour pairs whose contrast the design repair guarantees."""
    v = dict(re.findall(r"--([\w-]+): ([^;]+);", theme))
    sizes = {k: float(x[:-3]) for k, x in v.items() if k.startswith("text-") and x.endswith("rem")}
    surface, ink, primary, spacing = (v[k] for k in ("color-surface", "color-ink", "color-primary", "spacing"))
    pale, deep = (surface, ink) if is_light(surface) else (ink, surface)
    out = ["/* Written by graph/nodes/changes.py from looks.json: what the client asked to look different. */"]
    for key, look in looks.items():
        s = "#" + {"testimonial": "testimonials"}.get(key, key)
        scaled = lambda f: " ".join(f"--{k}: {x * f:.4f}rem;" for k, x in sizes.items())
        if n := look.get("heading"):
            out.append(f"{s} h1 {{ --title: {1.18 ** n:.3f}; }}" if key == "hero" else f"{s} h2 {{ {scaled(1.25 ** n)} }}")
        if n := look.get("text"):
            f = 1.18 ** n
            out += [f"{s} p, {s} address {{ {scaled(f)} }}", f"@layer base {{ {s} p {{ font-size: {sizes['text-base'] * f:.4f}rem; }} }}"]
        if a := look.get("align"):
            out.append(f"{s} :is(h1, h2) {{ text-align: {a}; margin-inline: {'auto' if a == 'center' else '0'}; }}")
        if look.get("text_align"):
            out.append(f"{s} p {{ text-align: center; margin-inline: auto; }}")
        if n := look.get("gap"):
            out += [f"{s} :is(ul, ol) {{ --spacing: calc({spacing} * {1.6 ** n:.3f}); }}", f"{s} :is(ul, ol) > li > * {{ --spacing: {spacing}; }}"]
        if n := look.get("pad"):
            out += [f"{s} > div {{ --spacing: calc({spacing} * {1.6 ** n:.3f}); padding-inline: calc({spacing} * 6); }}", f"{s} > div > * {{ --spacing: {spacing}; }}"]
        if scheme := look.get("scheme"):
            back, text = {"dark": (deep, pale), "light": (pale, deep), "grey": (surface, ink), "brand": (primary, surface)}[scheme]
            lead = primary if back == surface else text  # buttons and small headings: the brand colour only on its own ground
            tint = v["color-tint"] if back == surface else f"color-mix(in oklab, {back} 88%, {'#000' if scheme == 'brand' and is_light(text) else text})"
            out.append(f"{s} {{ --color-surface: {back}; --color-ink: {text}; --color-primary: {lead}; --color-button-dark: {lead}; --color-button-dark-text: {back}; --color-muted: {v['color-muted'] if back == surface else text}; --color-tint: {tint};"
                       f" background: {tint if scheme == 'grey' else back}; color: {text}; }}")
        if side := look.get("side"):
            out.append(f"@media (min-width: 768px) {{ {s} li > :first-child {{ order: {0 if side == 'left' else 2}; }} {s} li > :last-child {{ order: 1; }} }}")
        if n := look.get("columns"):
            out.append(f"@media (min-width: 640px) {{ {s} .photos {{ columns: {n}; }} }}")
    return "\n".join(out) + "\n"


def recolour(theme: str, colour: str) -> tuple[str, str]:
    """(the theme with this main colour, the colour used): moved lighter or darker until its words can be read on both backgrounds."""
    v = dict(re.findall(r"--color-([\w-]+): (#\w+);", theme))
    used = fit_primary(colour.upper(), v["surface"], v["tint"])
    for k, x in {"primary": used, **button_on_dark(v["surface"], v["ink"], used)}.items():
        theme = re.sub(rf"(--color-{k}: )#\w+;", rf"\g<1>{x};", theme)
    return theme, used


def _photos(site_dir: Path) -> list[str]:
    media = Path(site_dir, "src/assets/media")
    return sorted(f.name for f in media.iterdir() if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".avif") and f.name[0] != "_") if media.exists() else []


def _items(site: dict) -> dict[str, tuple[dict, dict]]:
    """The owner's list by name: {name: (group, item)}. A name that stands in two groups comes with its group."""
    code, groups = (site.get("languages") or [{"code": "en"}])[0]["code"], (site.get("catalogue") or {}).get("groups", [])
    names = [i["name"][code] for g in groups for i in g["items"]]
    return {i["name"][code] if names.count(i["name"][code]) == 1 else f"{g['name'][code]}: {i['name'][code]}": (g, i) for g in groups for i in g["items"]}


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+", re.sub(r"(?<=\d),(?=\d)", "", text)))  # 1,200 is 1200


PRICE = r"\d[\d,]*(?:\.\d+)?"


def _new_price(said: str, old: str) -> str:
    """"₹90" for "₹80 a loaf" is "₹90 a loaf": the owner says the number, the rest stays. New words replace the old price."""
    new, was = re.findall(PRICE, said), re.findall(PRICE, old)
    same = {w.lower() for w in WORD.findall(said)} <= {w.lower() for w in WORD.findall(old)}
    return re.sub(PRICE, new[0], old) if len(new) == len(was) == 1 and same else said.strip()


def _kinds(page: Page, photos: list[str], items=()) -> list[str]:
    keys = page.keys()
    listed = bool(items) and "catalogue" in keys
    return [k for k in KINDS if (k != "photo beside the About text" or photos and "about" in keys)
            and (k not in ("change a price", "take an item off the list") or listed)]


def answer_schema(page: Page, photos: list[str], kinds: list[str] = (), items=()) -> dict:
    """The changes of these kinds (default: all) for this page: only sections, texts and photos that exist can be named."""
    keys = page.keys()
    middle = [k for k in keys if k not in ("hero", "footer")]
    schema = ChangePlan.model_json_schema()
    d = schema["$defs"]
    def only(model, field, values):
        d[model]["properties"][field] = {"type": "string", "enum": values}
    only("Words", "text", list(page.texts()))
    for m in ("Move", "Remove"):
        only(m, "section", middle)
    only("Move", "other", [k for k in keys if k != "footer"])
    only("Steps", "other", [k for k in keys if k != "footer"])
    only("Look", "section", [k for k in keys if k != "footer"])
    only("Button", "goes_to", middle)
    only("AboutPhoto", "photo", photos or ["none"])
    for m in ("Price", "OffTheList"):
        only(m, "item", list(items) or ["none"])
    kinds = [*(kinds or _kinds(page, photos, items)), "none of these"]
    changes = schema["properties"]["changes"]["items"]
    changes.pop("discriminator", None)
    changes["anyOf"] = [x for x in changes.pop("oneOf") if d[x["$ref"].split("/")[-1]]["properties"]["do"]["const"] in kinds]
    schema["properties"]["changes"]["minItems"] = 1
    for m in d.values():
        m["required"] = list(m["properties"])  # a small model skips what is optional
    return schema


def _check(c, request: str, page: Page, site: dict, known: set[str], digits: set[str], photos: list[str]) -> None:
    """Only what is on the page can be changed, and new words come from the owner or from the site."""
    keys = page.keys()
    middle = [k for k in keys if k not in ("hero", "footer")]
    asked = PLAIN_STEMS | {stem(w) for w in WORD.findall(request)}
    def need(ok, problem):
        if not ok:
            raise EditError(problem)
    if c.do == "remove section" and c.section == "contact":
        raise Refused("the contact section has to stay")
    if c.do == "change words":
        need(c.text in page.texts(), f"there is no text '{c.text}'")
        need(c.new != page.texts()[c.text], f"{c.text} already says this")
        known, digits = asked | {stem(w) for w in WORD.findall(page.texts()[c.text])}, set(re.findall(r"\d+", request + page.texts()[c.text]))
    if c.do in ("move section", "remove section"):
        need(c.section in middle, f"'{c.section}' cannot be moved or removed")
    if c.do in ("move section", "add section with numbered steps"):
        need(c.other in keys and c.other != "footer" and (c.other, c.place) != ("hero", "directly before"), "the top section stays first and the footer last")
    if c.do == "move section":
        need(c.other != c.section, "a section cannot be placed next to itself")
        a, b = keys.index(c.section), keys.index(c.other)
        need(a - b != (1 if c.place == "directly after" else -1), f"{c.section} is already {c.place} {c.other}")
    if c.do == "change look":
        need(c.section in keys and c.section != "footer", f"there is no section '{c.section}'")
        need(not c.look.startswith("photos all") or page.component(c.section) == "ServicesRows", "only services shown in rows have photos at the side")
        need("column" not in c.look or c.section == "gallery", "only the gallery has columns")
        need("background" not in c.look or c.section != "hero" or not site.get("photo"), "the top shows a photo as its background")
    if c.do == "switch feature":
        need("gallery" not in c.feature or "gallery" in keys and site.get("gallery"), "there is no gallery with photos on the page")
        need(c.feature != "menu bar lies over the top photo" or site.get("photo") and page.component("hero") == "HeroCentered", "there is no photo across the top")
    if c.do == "add second button at the top":
        need(c.goes_to in middle, f"there is no section '{c.goes_to}'")
    if c.do in ("change a price", "take an item off the list"):
        items = _items(site)
        need("catalogue" in keys and c.item in items, f"there is no '{c.item}' on the list")
        if c.do == "take an item off the list":
            need(len(items) > 1, "it is the last item: remove the whole section instead")
        else:
            old = items[c.item][1]["price"]
            new = _new_price(c.price, old)
            need(new != old, f"{c.item} already costs {old}")
            # "₹180 to ₹200" for "it costs ₹200 now": an old number may only stay where the old price had several
            given = _numbers(request) | (_numbers(old) if len(re.findall(PRICE, old)) > 1 else set())
            need(_numbers(c.price) <= given and not unsupported(new, asked | {stem(w) for w in WORD.findall(old)}),
                 "give only the new price, with the number the owner wrote")
    if c.do == "photo beside the About text":
        need("about" in keys and c.photo in photos, "there is no such photo or no About section")
    new = {"change words": lambda: [c.new], "add second button at the top": lambda: [c.label],
           "add section with numbered steps": lambda: [c.headline, *(x for s in c.steps for x in (s.title, s.detail))]}.get(c.do, list)()
    for text in new:
        need(not (w := unsupported(text, known)), f"these words are neither in the request nor on the site: {', '.join(w)}. Use only the owner's words")
        need(set(re.findall(r"\d+", text)) <= digits, "a number that is neither in the request nor on the site")


def _carry_out(c, page: Page, looks: dict, site: dict) -> str:
    """Apply one checked change; returns it in plain words for the owner."""
    if c.do == "change words":
        page.set_text(c.text, c.new)
        return f"{c.text} now says \"{c.new}\""
    if c.do == "move section":
        page.place(page.lines.pop(page.at(c.section)), c.place, c.other)
        return f"{c.section} moved {c.place} {c.other}"
    if c.do == "remove section":
        page.lines.pop(page.at(c.section))
        return f"{c.section} removed"
    if c.do in ("change a price", "take an item off the list"):
        group, item = _items(site)[c.item]
        if c.do == "change a price":
            was, item["price"] = item["price"], _new_price(c.price, item["price"])
            return f"{c.item} now costs {item['price']}" + (f" (it was {was})" if was else "")
        group["items"].remove(item)
        site["catalogue"]["groups"] = [g for g in site["catalogue"]["groups"] if g["items"]]
        return f"{c.item} taken off the list"
    if c.do == "change look":
        look = looks.setdefault(c.section, {})
        if c.look in STEP:
            k, n = STEP[c.look]
            look[k] = max(-3, min(3, look.get(k, 0) + n))
        else:
            k, look_value = SET[c.look]
            look[k] = look_value
        return f"{c.section}: {c.look}"
    if c.do == "switch feature":
        if "menu bar" in c.feature:
            page.layout("sticky" if "stays" in c.feature else "overPhoto", c.on)
        else:
            page.edit("gallery", {"photo names": "names", "gallery photo": "enlarge", "gallery is": "swipe"}[" ".join(c.feature.split()[:2])], c.on)
        return f"{c.feature}: {'on' if c.on else 'off'}"
    if c.do == "add second button at the top":
        ids = {k.split("-")[0]: a for k, a in ANCHORS.items()}
        page.edit("hero", "second", {"text": c.label, "href": "#" + ids.get(c.goes_to, c.goes_to)})
        return f"second button \"{c.label}\""
    if c.do == "photo beside the About text":
        page.edit("about", "photo", c.photo)
        return f"{c.photo} beside About"
    keys = page.keys()
    if "steps" in keys:
        page.lines.pop(page.at("steps"))
    page.place(put(put("  <Steps />", "headline", c.headline), "items", [s.model_dump() for s in c.steps]), c.place, c.other)
    return f"new section \"{c.headline}\" {c.place} {c.other}"


class Kinds(BaseModel):
    kinds: list[str] = Field(min_length=1, max_length=3)


def choose(generate, request: str, page: Page, photos: list[str], error: str = "", items: dict | None = None) -> ChangePlan:
    """Two small questions instead of one large one: which kind of change, then the details of only that kind.
    Asked everything at once, the model answered "change words" to nearly every request (8 of 28, Dec 27)."""
    sections = "Sections from top to bottom:\n" + "\n".join(f"- {k}: {WHAT[k]}" for k in page.keys())  # noqa: SIM118
    ask = f"\n\nOwner's request: {request}" + (f"\n\nYour previous answer was rejected: {error}\nChoose again." if error else "")
    names = _kinds(page, photos, items)
    schema = Kinds.model_json_schema()
    schema["properties"]["kinds"]["items"] = {"type": "string", "enum": names}
    kinds = Kinds.model_validate_json(generate(sections + "\n\nKinds of change:\n" + "\n".join(f"- {k}: {KINDS[k]}" for k in names) + ask,
                                               system=SYSTEM_KIND, schema=schema)).kinds
    kinds = [k for k in dict.fromkeys(kinds) if k in names] or names
    prompt = sections
    if "change words" in kinds:
        prompt += "\n\nTexts on the page:\n" + "\n".join(f"- {k}: {v}" for k, v in page.texts().items())
    # the answer format allows only these, but the model does not see the format: without the list in the prompt it guesses
    if "change look" in kinds:
        prompt += '\n\nLooks for one section ("heading" is its title, "text" is everything else in it):\n' + "\n".join(f"- {x}" for x in get_args(LOOKS))
    if "switch feature" in kinds:
        prompt += "\n\nFeatures:\n" + "\n".join(f"- {x}" for x in get_args(FEATURES))
    if "photo beside the About text" in kinds:
        prompt += f"\n\nPhotos: {', '.join(photos)}"
    if {"change a price", "take an item off the list"} & set(kinds):
        prompt += "\n\nItems on the list and what they cost:\n" + "\n".join(f"- {k}: {i['price'] or 'no price'}" for k, (_, i) in items.items())
    prompt += "\n\nWhen nothing listed here does what the owner asks, answer \"none of these\" and repeat the request."
    plan = ChangePlan.model_validate_json(generate(prompt + ask, system=SYSTEM, schema=answer_schema(page, photos, kinds, items or ())))
    quoted = {q.casefold(): q for q in re.findall(r'["\u201c]([^"\u201d]+)["\u201d]', request)}
    for c in plan.changes:
        if c.do == "change words":  # the owner's own capitals
            c.new = quoted.get(c.new.strip().casefold(), c.new.strip())
    colours = [c for c in plan.changes if c.do == "change the main colour"]  # often given twice; a page has one
    plan.changes = [c for c in plan.changes if c not in colours[1:] or c is colours[0]]
    return plan


def customise(generate, request: str, site_dir: Path, max_tries=3) -> tuple[dict[str, str], str]:
    """One change request. Returns the previous text of each changed file and, in plain words, what was done."""
    site_dir = Path(site_dir)
    read = lambda p: (site_dir / p).read_text(encoding="utf-8")
    if not (site_dir / "src/looks.json").exists():  # a site made before that list existed has no parts to switch on
        return build_edits(generate, request, site_dir, plan_scope(generate, request, site_dir)), "edited the code of the page"
    files = [INDEX, *(f"src/pages/{c}.astro" for c in LANGUAGES if (site_dir / f"src/pages/{c}.astro").exists())]
    old = {p: read(p) for p in [*files, "src/looks.json", "src/styles/looks.css", "src/site.json", THEME, ICON]}
    site, photos = json.loads(old["src/site.json"]), _photos(site_dir)
    source = " ".join([request, old[INDEX], json.dumps(site, ensure_ascii=False)])
    known, digits = PLAIN_STEMS | {stem(w) for w in WORD.findall(source)}, set(re.findall(r"\d+", source))
    plan, error = None, ""
    for _ in range(max_tries):
        try:
            site = json.loads(old["src/site.json"])
            plan = choose(generate, request, Page(old[INDEX]), photos, error, _items(site))
            pages, looks, done, theme = [Page(old[p]) for p in files], json.loads(old["src/looks.json"]), [], old[THEME]
            if len(set(same := [(c.section, (STEP | SET)[c.look][0]) for c in plan.changes if c.do == "change look"])) < len(same):
                raise EditError("two changes of the same thing in one section")
            for c in (x for x in plan.changes if x.do != "none of these"):
                if c.do == "change the main colour":
                    given = re.findall(r"#[0-9A-Fa-f]{6}\b", request)
                    colour = (given[0] if len(given) == 1 else c.colour).upper()
                    was, (theme, used) = theme, recolour(theme, colour)
                    if theme == was:
                        raise Refused(f"{used} is already the main colour")
                    done.append(f"the main colour is now {used}" + (f" ({colour} would be hard to read here)" if used != colour else ""))
                    continue
                _check(c, request, pages[0], site, known, digits, photos)
                was = (pages[0].lines[:], json.dumps(looks), json.dumps(site))
                said = _carry_out(c, pages[0], looks, site)
                if (pages[0].lines, json.dumps(looks), json.dumps(site)) == was:
                    raise EditError(f"the page already has this: {said}")
                done.append(said)
                if c.do in ("move section", "remove section", "switch feature", "photo beside the About text"):  # words of other languages stay as approved
                    for p in pages[1:]:
                        _carry_out(c, p, looks, site)
            if done and theme == old[THEME] and (pages[0].lines, looks, site) == (Page(old[INDEX]).lines, json.loads(old["src/looks.json"]), json.loads(old["src/site.json"])):
                raise EditError("these changes cancel each other out: give only the one that was asked for")
            break
        except Refused:
            raise
        except (ValidationError, EditError, StopIteration) as e:
            plan, error = None, str(e)[:400]
    if plan is None:  # nothing on the list could be filled in: edit the code instead
        plan, done = ChangePlan(changes=[Other(do="none of these", request=request)]), []
    if done:
        if len(files) > 1 and any(c.do == "change words" for c in plan.changes):
            done.append("the other languages keep their words")
        moved = any(c.do in ("move section", "remove section", "add section with numbered steps") for c in plan.changes)
        new = {p: page.tidy() if moved else "\n".join(page.lines) for p, page in zip(files, pages)}
        new |= {"src/looks.json": json.dumps(looks, indent=2) + "\n", "src/styles/looks.css": looks_css(looks, theme), THEME: theme,
                ICON: old[ICON].replace(*(re.search(r"--color-primary: (#\w+);", t)[1] for t in (old[THEME], theme))),
                "src/site.json": json.dumps(site, indent=2, ensure_ascii=False)}  # the owner's own list only: see _carry_out
        old = {p: t for p, t in old.items() if new[p] != t}
        restore(site_dir, {p: new[p] for p in old})
    else:
        old = {}
    if rest := [c.request for c in plan.changes if c.do == "none of these"]:
        what = request if not done else "; ".join(rest)
        try:
            before = build_edits(generate, what, site_dir, plan_scope(generate, what, site_dir))
            now = " ".join(Page(read(INDEX)).texts().values())
            if (w := unsupported(now, known)) or not set(re.findall(r"\d+", now)) <= digits:
                restore(site_dir, before)
                raise EditError(f"the edit brought in words or numbers that nobody gave: {', '.join(w)}")
            old = before | old
            done.append("edited the code of the page, please check: " + ", ".join(before))
        except (EditError, ValueError) as e:
            if not done:
                raise
            done.append(f"NOT done: {what} ({str(e)[:200]})")
    return old, "; ".join(done)
