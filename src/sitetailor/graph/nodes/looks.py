"""Two more designs for the same words, so the owner chooses between three pages instead of judging one.

The model proposes colours and fonts; code gives each design its own page top, services layout and order, so that they
differ in more than colour. The words stay the same: the owner compares looks, and one check of the facts covers all three.
"""
import colorsys
import re
import shutil
from pathlib import Path

from playwright.sync_api import sync_playwright
from pydantic import BaseModel, Field, ValidationError

from sitetailor.graph.nodes.assembler import assemble, installed
from sitetailor.schemas.brand_brief import BrandBrief
from sitetailor.schemas.design_spec import (
    DesignSpec,
    Palette,
    Typography,
    answer_schema,
    calm,
    design_problems,
    other_layouts,
    repair_contrast,
    repair_wording,
)
from sitetailor.schemas.translation import page_copy
from sitetailor.tools.browser import launch, serve

SYSTEM = """You are a senior brand designer. A small business has one website design and wants to compare it with others.
Propose the colours and fonts of the other designs. They must be clearly different from the first one and from each other:
another main colour, other fonts, another mood. Each must still suit this business, its place and its customers.
Large areas stay neutral: white, near-white, grey or near-black. The primary colour is for buttons, icons and small details.
Fonts: real Google Fonts; a heading face with character, a body face that is easy to read.
Rationale: one or two sentences to the business owner about why this look suits them. Say what the design does, never what it avoids.
Answer only with JSON matching the schema."""
NAMED_COLOUR = re.compile(r"#[0-9a-f]{6}\b|\b(red|orange|yellow|green|teal|turquoise|blue|navy|indigo|purple|violet|pink|magenta|maroon|saffron|gold|brown|terracotta)\b", re.IGNORECASE)

HANDWRITING = {"Pacifico", "Gloria Hallelujah", "Kaushan Script", "Patrick Hand", "Caveat", "Dancing Script", "Kalam", "Satisfy", "Lobster", "Great Vibes", "Sacramento", "Shadows Into Light", "Indie Flower", "Amatic SC", "Permanent Marker"}  # hard to read in long headlines


class Look(BaseModel):
    palette: Palette
    typography: Typography
    radius_px: int = Field(ge=0, le=32)
    rationale: str


class Looks(BaseModel):
    looks: list[Look] = Field(min_length=2, max_length=2)


def _same_colour(a: str, b: str) -> bool:
    """Closer than a twelfth of the colour circle; greys have no hue and are the same as each other only."""
    (ha, _, sa), (hb, _, sb) = (colorsys.rgb_to_hls(*(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))) for c in (a, b))
    if min(sa, sb) < 0.12:
        return max(sa, sb) < 0.12
    return min(abs(ha - hb), 1 - abs(ha - hb)) < 1 / 12


def other_looks(generate, brief: BrandBrief, first: DesignSpec, max_tries=3) -> list[DesignSpec]:
    """Two designs beside `first`. Fewer when the model cannot give valid ones: the owner then chooses from what there is."""
    fonts = answer_schema(brief, first=True)["$defs"]["Typography"]["properties"]
    schema = Looks.model_json_schema()
    for role in ("heading", "body"):
        if "enum" in fonts[role]:
            used = {first.style.typography.heading} | HANDWRITING if role == "heading" else set()
            schema["$defs"]["Typography"]["properties"][role]["enum"] = [f for f in fonts[role]["enum"] if f not in used]
    base = ("Other looks for this business:\n" + brief.model_dump_json(indent=1, include={"company_name", "business_summary", "location", "theme"})
            + "\n\nThe first design has:\n" + first.style.model_dump_json(indent=1) + "\n\nGive two other looks.")
    accepted = design_problems(first, brief)  # about the words, which stay: only the look is judged here
    named = NAMED_COLOUR.search(f"{brief.theme} {brief.business_summary}")
    prompt, found, spare = base, [], []
    for _ in range(max_tries):
        raw, problems = generate(prompt, system=SYSTEM, schema=schema), []
        try:
            made = Looks.model_validate_json(raw).looks
        except ValidationError as e:
            made, problems = [], [err["msg"] + " at " + ".".join(map(str, err["loc"])) for err in e.errors()[:5]]
        for look in made:
            style = first.style.model_copy(update={"palette": look.palette, "typography": look.typography, "radius_px": look.radius_px})
            spec = first.model_copy(update={"style": style, "rationale": look.rationale})
            spec = repair_wording(repair_contrast(spec if brief.bold_colour else calm(spec)), None)
            t, primary, before = spec.style.typography, spec.style.palette.primary, [first, *found]
            wrong = [w for w in design_problems(spec, brief) if w not in accepted]
            close = [f"the heading font {t.heading} is already used"] if any(t.heading == s.style.typography.heading for s in before) else []
            if not named and any(_same_colour(primary, s.style.palette.primary) for s in before):
                close.append(f"the primary colour {look.palette.primary} is too close to that of another design; use a different hue")
            if wrong or close:
                problems += wrong + close
                spare += [] if wrong else [spec]  # good, but like another one: better than none
            elif len(found) < 2:
                found.append(spec)
        if len(found) == 2:
            break
        prompt = (base + "".join(f"\nAlready chosen: primary {s.style.palette.primary}, headings {s.style.typography.heading}." for s in found)
                  + "\n\nThese ideas had problems, give others:\n- " + "\n- ".join(problems))
    return [page.model_copy(update={"style": s.style, "rationale": s.rationale})
            for page, s in zip(other_layouts(first, bool(brief.media_paths)), (found + spare)[:2], strict=False)]


def same_words(brief: BrandBrief, first: DesignSpec, other: DesignSpec, texts: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    """The first design's translations under the keys of a design with the same words in another order."""
    source, wanted = page_copy(brief, first), page_copy(brief, other)
    return {code: {k: by_words[v] for k, v in wanted.items() if v in by_words}
            for code, made in texts.items() for by_words in [{v: made[k] for k, v in source.items() if k in made}]}


def drafts(brief: BrandBrief, designs: list[tuple[DesignSpec, dict]], folder: Path, name: str, build) -> list[Path | None]:
    """A built page and a picture of it for every design: <name>-<n>/ and <name>-<n>.png. They are for looking at only;
    the site itself is made, checked and repaired after the approval. None where a draft could not be made."""
    work, out = folder / "work", []
    for n, (spec, texts) in enumerate(designs):
        page = folder / f"{name}-{n}"
        shutil.rmtree(page, ignore_errors=True)
        assemble(brief, spec, work, translations=texts)
        ok, _ = (False, "") if out and not out[-1] and not installed(work) else build(work)  # no packages: do not wait for npm three times
        ok = ok and (work / "dist" / "index.html").is_file()
        if ok:
            shutil.copytree(work / "dist", page)
        out.append(page if ok else None)
    with sync_playwright() as p:
        browser = launch(p)
        for page in filter(None, out):
            with serve(page) as url:
                tab = browser.new_page(viewport={"width": 1280, "height": 900}, reduced_motion="reduce")
                tab.goto(url, wait_until="load")
                tab.evaluate("document.fonts.ready.then(() => true)")
                tab.screenshot(path=str(page) + ".png", full_page=True, clip={"x": 0, "y": 0, "width": 1280, "height": 1800})
                tab.close()
        browser.close()
    return out
