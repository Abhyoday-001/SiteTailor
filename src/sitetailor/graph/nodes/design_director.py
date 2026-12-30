"""Design stage: brief (+ feedback) -> validated DesignSpec -> static HTML preview."""
import html
import json
import re
from pathlib import Path
from urllib.parse import quote_plus

from pydantic import ValidationError

from sitetailor.assets.ui_primitives import menu
from sitetailor.graph.nodes.looks import same_words
from sitetailor.llm import skills
from sitetailor.schemas.brand_brief import BrandBrief
from sitetailor.schemas.claims import finish, ground
from sitetailor.schemas.design_spec import (
    DesignSpec,
    answer_schema,
    design_problems,
    repair,
    tint,
)
from sitetailor.schemas.translation import LANGUAGES, page_copy, translated

SYSTEM = """You are a senior brand and web designer. Propose the design direction for a small business's one-page website.
Make it specific to this business, its place and its customers. Avoid the generic AI look:
no purple/blue gradients by default, no neon, no large areas of bright colour unless the client asks, no stock phrases like
"Welcome to" or "Elevate your", no lorem ipsum.
Fonts: pick real Google Fonts that suit this brand.
Copy: every section gets a real headline; content sections get 1-3 sentences in the brand's voice.
The hero says what the business offers; its headline is never just the business name. Never repeat the owner's `about` text.
Facts: use only facts from the brief. Never invent addresses, phone numbers, prices, opening hours,
dates, awards, staff names or customer reviews. Offer only the services the brief names, and do not add
equipment, materials, methods, features or results it does not mention. If a detail is missing, write copy that does not need it.
Rationale: 2-3 sentences addressed to the business owner explaining why this look suits them, in terms of
their customers, products and place. Say what the design does, never what it avoids: do not mention AI,
templates, gradients, clichés, "generic", stock images, the number of sections, fixes or these instructions.
Answer only with JSON matching the schema."""


REWRITE = """You correct the text of a small business's website. Each text says something the business brief does not.
Rewrite it so that it says only what the brief says, in natural, friendly sentences of about the same length.
Do not use the listed words, or other words for the same claim. Use the brief's own words for products, people and places,
and simple words such as visit, ask, choose, find. Never mention quality, safety, methods, materials, staff, results,
numbers or ways to get in touch that the brief does not state. Each text says something of its own: never list all the services in the text of one service.
Answer only with JSON: the same keys, each with its new text."""


COLOUR_WISH = re.compile(r"\b(colou?r\w*|bold\w*|bright\w*|vibrant|vivid|band)\b", re.IGNORECASE)


class DesignError(RuntimeError):
    pass


def _prompt(brief: BrandBrief, feedback: str | None, previous: DesignSpec | None) -> str:
    parts = ["Business brief:\n" + brief.model_dump_json(indent=1, exclude={"logo_path", "media_paths", "projects", "catalogue", "register_of_work", "catalogue_kind", "enquiry_email", "enquiry_whatsapp", "enquiry_questions", "error_dsn", "languages", "action_label", "action_url", "bold_colour"}, exclude_none=True),
             menu(brief)]
    if brief.bold_colour:
        parts.append("The client wants large areas in the brand colour: use hero_background brand.")
    if previous and feedback:
        parts.append("Current approved-so-far proposal:\n" + previous.model_dump_json(indent=1))
        parts.append(f"The client asked for this change: {feedback}\n"
                     "Apply exactly that change and keep everything else the same.")
    return "\n\n".join(parts)


def propose(generate, brief: BrandBrief, feedback=None, previous=None, max_tries=3) -> DesignSpec:
    """Ask the model for a DesignSpec; re-ask with the concrete errors until it passes the checks."""
    base = _prompt(brief, feedback, previous)
    prompt, problems = base, []
    # large areas of brand colour are the owner's choice: in the brief, or asked for (or accepted) at the approval gate
    bold = brief.bold_colour or bool(previous and (previous.hero_background == "brand" or COLOUR_WISH.search(feedback or "")))
    for _ in range(max_tries):
        raw = generate(prompt, system=skills.system(SYSTEM, "design"), schema=answer_schema(brief, bold, first=previous is None))
        try:
            spec = repair(DesignSpec.model_validate_json(raw), brief, add=previous is None, bold=bold)
            problems = design_problems(spec, brief)
        except ValidationError as e:
            problems = [err["msg"] + " at " + ".".join(map(str, err["loc"])) for err in e.errors()[:5]]
        if not problems:
            # the owner's words count as facts, and so does the copy they already accepted
            approved = (feedback or "", *(page_copy(brief, previous).values() if previous else ()))
            spec = ground(spec, brief, lambda bad: _rewrite(generate, brief, bad), approved)
            return spec if previous else finish(spec, brief)
        prompt = (base + "\n\nYour previous answer:\n" + raw[:6000] +
                  "\n\nIt had these problems. Fix only these and keep everything else:\n- " + "\n- ".join(problems))
    raise DesignError("; ".join(problems))


def _rewrite(generate, brief: BrandBrief, bad: dict[str, tuple[str, list[str] | str]]) -> dict[str, str]:
    facts = brief.model_dump_json(indent=1, include={"company_name", "business_summary", "location", "theme", "contact_details", "services", "about"}, exclude_none=True)
    prompt = f"Business brief:\n{facts}\n\nTexts to rewrite:\n" + json.dumps(
        {k: {"text": t, "problem" if isinstance(w, str) else "words the brief does not support": w} for k, (t, w) in bad.items()}, indent=1, ensure_ascii=False)
    schema = {"type": "object", "properties": {k: {"type": "string"} for k in bad}, "required": list(bad)}
    try:
        made = json.loads(generate(prompt, system=REWRITE, schema=schema))
    except json.JSONDecodeError:  # answer cut off: ground() falls back to the brief's words
        return {}
    return made if isinstance(made, dict) else {}


def render_preview(brief: BrandBrief, spec: DesignSpec, translations: dict[str, dict[str, str]] | None = None, picture: str | None = None) -> str:
    """Static, dependency-free HTML preview of the proposal for the approval gate, every language beside the English."""
    others = {c: (LANGUAGES[c], text, translated(spec, text)) for c, text in (translations or {}).items()}
    e = html.escape
    p, t = spec.style.palette, spec.style.typography
    fonts = "".join(  # one link per family: an unknown family makes Google reject the whole request
        f'<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family={quote_plus(f)}:wght@400;700&display=swap">'
        for f in dict.fromkeys((t.heading, t.body, *(f for lang, _, _ in others.values() for f in lang.fonts or ()))))
    swatches = "".join(
        f'<div class="sw"><span style="background:{v}"></span>{k}<br><code>{v}</code></div>'
        for k, v in {**p.model_dump(), "tint": tint(p, spec.hero_background == "brand")}.items())

    def copy(s):
        return (f"<h2>{e(s.headline)}</h2><p>{e(s.body)}</p>"
                + (f'<ul>{"".join(f"<li><b>{e(i.title)}</b> {e(i.detail)}</li>" for i in s.items)}</ul>' if s.items else ""))

    sections = "".join(
        f'<section class="s"><small>{e(s.kind)}</small><div class="langs"><div>{copy(s)}</div>'
        + "".join(f'<div lang="{c}">{copy(tr.sections[n])}</div>' for c, (_, _, tr) in others.items()) + "</div></section>"
        for n, s in enumerate(spec.sections))
    languages = "" if brief.languages == ["en"] else (
        "<p>Languages: " + ", ".join(f"<b>{e(LANGUAGES[c].native)}</b> ({LANGUAGES[c].name})" for c in brief.languages)
        + f". Main page: {LANGUAGES[brief.languages[0]].name}."
        + ("" if "en" in brief.languages else " The English draft is shown for comparison only and will not be on the site.")
        + " A machine wrote the translations: have a fluent reader check them before approving."
        + " To change one, choose edit and start with its code, for example <code>"
        + next(c for c in brief.languages if c != "en") + ": ...</code></p>")
    lang_css = "".join(f"[lang={c}]{{font-family:'{lang.fonts[1]}',sans-serif}} [lang={c}] h2{{font-family:'{lang.fonts[0]}',serif}}\n"
                       for c, (lang, _, _) in others.items() if lang.fonts)
    r, u = spec.style.radius_px, spec.style.spacing_unit_px
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Design preview: {e(brief.company_name)}</title>
{fonts}
<style>
body{{margin:0;background:{p.surface};color:{p.ink};font:16px/1.6 '{t.body}',sans-serif}}
h1,h2{{font-family:'{t.heading}',serif;line-height:1.15;margin:.2em 0}}
h1{{font-size:{16 * t.scale_ratio ** 4:.0f}px}} h2{{font-size:{16 * t.scale_ratio ** 2:.0f}px;color:{p.primary}}}
.wrap{{max-width:960px;margin:auto;padding:{u * 6}px {u * 3}px}}
.s{{border:1px solid {p.muted};border-radius:{r}px;padding:{u * 4}px;margin:{u * 3}px 0}}
small{{color:{p.muted};text-transform:uppercase;letter-spacing:.1em}}
.sw{{display:inline-block;margin:0 {u * 2}px {u * 2}px 0;font-size:13px}}
.sw span{{display:block;width:72px;height:48px;border-radius:{r}px;border:1px solid {p.muted}}}
.btn{{display:inline-block;background:{p.primary};color:{p.surface};padding:{u * 2}px {u * 4}px;border-radius:{r}px}}
.langs{{display:flex;flex-wrap:wrap;gap:{u * 4}px}} .langs>div{{flex:1 1 280px}}
{lang_css}.note{{border-left:4px solid {p.accent};padding-left:{u * 2}px}}
</style></head><body><div class="wrap">
<small>Design proposal</small><h1>{e(brief.company_name)}</h1>
<p class="note">{e(spec.rationale)}</p>
<p>Headings: <b>{e(t.heading)}</b> · Body: <b>{e(t.body)}</b> · Scale {t.scale_ratio} · Radius {r}px · Hero background: {spec.hero_background} · Drawing: {spec.artwork}</p>
{f'<p><img src="{e(picture)}" alt="The page as it would look" style="width:100%"></p>' if picture else ""}{languages}<div>{swatches}</div><p><span class="btn">{e(brief.action_label or "Get in touch")}</span></p>
{sections}
</div></body></html>"""


def make_node(propose_fn, out_dir: Path, translate_fn=None, looks_fn=None, draft_fn=None):
    """propose_fn(brief, feedback, previous) -> DesignSpec. Writes a versioned preview per proposal.
    translate_fn(brief, spec, codes, feedback, previous) -> {code: strings}, for briefs with other languages.
    looks_fn(brief, spec) -> more designs for the same words, beside the first proposal.
    draft_fn(brief, [(spec, translations)], folder, name) -> the built draft page of each, or None."""
    out_dir = Path(out_dir)

    def design_director(state):
        brief = BrandBrief(**state["brief"])
        previous = DesignSpec(**state["design"]) if state.get("design") else None
        feedback, texts = state.get("feedback"), state.get("translations") or {}
        codes = [c for c in brief.languages if c != "en"]
        only = re.match(r"\s*(\w+)\s*:\s*(\S.*)", feedback or "", re.DOTALL)
        if previous and only and only[1].lower() in texts:  # "hi: ..." changes that translation, not the design
            spec, code = previous, only[1].lower()
            texts = texts | translate_fn(brief, spec, [code], only[2], texts)
        else:
            spec = propose_fn(brief, feedback, previous)
            if codes and translate_fn is None:
                raise DesignError("the brief asks for other languages but no translator is configured")
            old = page_copy(brief, previous) if previous and texts else None
            if codes and page_copy(brief, spec) != old:  # a pure colour or font change keeps the approved wording
                texts = translate_fn(brief, spec, codes, None, None)
        out_dir.mkdir(parents=True, exist_ok=True)
        version = len(state.get("revisions", [])) + 1
        designs = [(spec, texts)]
        if looks_fn and previous is None:
            designs += [(s, same_words(brief, spec, s, texts)) for s in looks_fn(brief, spec)]
        pages = draft_fn(brief, designs, out_dir / "drafts", f"v{version}") if draft_fn else [None] * len(designs)
        options = []
        for (s, t), page, letter in zip(designs, pages, ("", "-b", "-c"), strict=False):
            path = out_dir / f"preview-v{version}{letter}.html"
            path.write_text(render_preview(brief, s, t, page and f"drafts/{page.name}.png"), encoding="utf-8")
            (out_dir / f"design-v{version}{letter}.json").write_text(json.dumps(s.model_dump(), indent=2), encoding="utf-8")
            options.append({"design": s.model_dump(), "translations": t, "preview_path": str(path), "draft": page and str(page)})
        if texts:
            (out_dir / f"translations-v{version}.json").write_text(json.dumps(texts, indent=2, ensure_ascii=False), encoding="utf-8")
        return {"design": spec.model_dump(), "translations": texts, "preview_path": options[0]["preview_path"], "options": options, "feedback": None}

    return design_director
