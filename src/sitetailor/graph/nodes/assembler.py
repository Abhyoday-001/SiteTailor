"""Deterministic baseline site: approved DesignSpec -> Astro project. No model call."""
import html
import json
import re
import shutil
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

from sitetailor.assets.brand_importer import import_assets, item_photo, project_photo
from sitetailor.assets.ui_primitives import CATALOG
from sitetailor.schemas.brand_brief import BrandBrief
from sitetailor.schemas.claims import PLAIN_STEMS, WORD, stem
from sitetailor.schemas.design_spec import (
    DesignSpec,
    StyleTokens,
    contrast,
    is_light,
    tint,
)
from sitetailor.schemas.translation import LANGUAGES, translated
from sitetailor.tools.runner import run

TEMPLATE = Path(__file__).resolve().parents[4] / "templates" / "astro-onepage"
# section kind -> id on the page = key of its menu label in translation.Language.menu
ANCHORS = {"about": "about", "highlights": "highlights", **{k: "services" for k in CATALOG if k.startswith("services")},
           "testimonial": "testimonials", "gallery": "gallery", "projects": "projects", "catalogue": "catalogue", "register": "register"}
# how About is set beside each way of showing services
ABOUT_LOOK = {"services-rows": "statement", "services-mosaic": "statement", "services-menu": "centred"}
TEXT_STEPS = {"sm": -1, "base": 0, "lg": 1, "xl": 2, "2xl": 3, "3xl": 4, "4xl": 5}


def button_on_dark(surface: str, ink: str, primary: str) -> dict[str, str]:
    """The button on a dark top or a photo: the brand colour, unless it is nearly as dark as what is behind it."""
    dark, pale = (ink, surface) if is_light(surface) else (surface, ink)
    seen = contrast(primary, dark) >= 2
    return {"button-dark": primary if seen else pale, "button-dark-text": surface if seen else dark}


def tokens_to_theme(style: StyleTokens, languages: list[str] = (), bold: bool = False) -> str:
    """Tailwind v4 @theme from the tokens. Defaults are reset, so stock palette/fonts are unreachable."""
    p, t = style.palette, style.typography
    lines = ["--color-*: initial;", "--font-*: initial;", "--text-*: initial;", "--radius-*: initial;"]
    lines += [f"--color-{k}: {v};" for k, v in {**p.model_dump(), "tint": tint(p, bold)}.items()]
    lines += [f"--color-{k}: {v};" for k, v in button_on_dark(p.surface, p.ink, p.primary).items()]
    lines += [f'--font-heading: "{t.heading}", Georgia, serif;', f'--font-body: "{t.body}", system-ui, sans-serif;']
    lines += [f"--text-{k}: {t.scale_ratio ** n:.4f}rem;" for k, n in TEXT_STEPS.items()]
    # Tailwind steps are multiples of --spacing; half the unit keeps p-4 = 2 units (= 16px at an 8px unit)
    lines += [f"--radius-brand: {style.radius_px}px;", f"--spacing: {style.spacing_unit_px / 2:g}px;"]
    return "/* Generated from the approved DesignSpec. */\n@theme {\n" + "".join(f"  {x}\n" for x in lines) + "}\n" + "".join(
        # the brand font stays first for Latin text (company name); the script's own font covers the rest
        f':root:lang({c}) {{ --font-heading: "{t.heading}", "{f[0]}", serif; --font-body: "{t.body}", "{f[1]}", sans-serif; }}\n'
        for c in languages if (f := LANGUAGES[c].fonts))


def _js(s: str) -> str:
    return "{" + json.dumps(s, ensure_ascii=False) + "}"


def service_photos(brief: BrandBrief, spec: DesignSpec) -> list[str]:
    """One of the owner's photos per service, matched by the words of its file name; [] unless every service has its own.
    The first photo is the hero's. A word that many photos share ("temple") counts for less."""
    items = next((s.items for s in spec.sections if s.kind.startswith("services")), [])
    names = {Path(m).name: {stem(w) for w in WORD.findall(Path(m).stem.replace("_", "-"))} - PLAIN_STEMS for m in brief.media_paths[1:]}
    def score(item, name):
        return sum(1 / sum(w in x for x in names.values()) for w in {stem(w) for w in WORD.findall(f"{item.title} {item.source}")} & names[name])
    out = {}
    for _, n, name in sorted(((-score(i, x), n, x) for n, i in enumerate(items) for x in names if score(i, x)), key=lambda t: t):
        if n not in out and name not in out.values():
            out[n] = name
    return [out[n] for n in range(len(items))] if len(out) == len(items) else []


def projects(brief: BrandBrief, texts: dict[str, dict[str, str]]) -> list[dict]:
    """The owner's projects as the site needs them. Without a text and a photo there is nothing to fill a page of its own."""
    out = []
    for n, p in enumerate(brief.projects, 1):
        plain = unicodedata.normalize("NFKD", p.name).encode("ascii", "ignore").decode().lower()
        slug = re.sub(r"[^a-z0-9]+", "-", plain).strip("-") or f"project-{n}"
        out.append({"slug": f"{slug}-{n}" if any(o["slug"] == slug for o in out) else slug, "name": p.name, "place": p.place,
                    "detail": {c: [texts.get(c, {}).get(f"project.{n}.{k}", t) for k, t in enumerate(p.paragraphs(), 1)] for c in brief.languages},
                    "photos": [project_photo(n, k, m) for k, m in enumerate(p.photos, 1)], "page": bool(p.paragraphs() or p.photos)})
    return out


def catalogue(brief: BrandBrief, texts: dict[str, dict[str, str]]) -> dict:
    """The owner's menu, catalogue or price list as the site needs it: names and texts by language, prices as written."""
    def said(key, own):
        return {c: texts.get(c, {}).get(key, own) for c in brief.languages}
    return {"kind": brief.catalogue_kind, "groups": [{"name": said(f"list.{n}", g.name), "items": [
        {"name": said(f"list.{n}.{k}", i.name), "detail": said(f"list.{n}.{k}.detail", i.detail), "price": i.price,
         "photo": item_photo(n, k, i.photo) if i.photo else None} for k, i in enumerate(g.items, 1)]} for n, g in enumerate(brief.catalogue, 1)]}


def register(brief: BrandBrief, texts: dict[str, dict[str, str]]) -> dict | None:
    if not (table := brief.register_of_work):
        return None
    return {"columns": {c: [texts.get(c, {}).get(f"column.{n}", h) for n, h in enumerate(table.columns, 1)] for c in brief.languages}, "rows": table.rows}


def enquiry(brief: BrandBrief, spec: DesignSpec, texts: dict[str, dict[str, str]]) -> dict | None:
    """The enquiry form: where it goes, what it can be about (the services on the page) and the owner's own questions, by language."""
    if not (brief.enquiry_email or brief.enquiry_whatsapp):
        return None
    pages = {c: translated(spec, texts[c]) if c != "en" else spec for c in brief.languages}
    return {"email": brief.enquiry_email, "whatsapp": brief.enquiry_whatsapp,
            "topics": {c: [i.title for s in p.sections if s.kind.startswith("services") for i in s.items] for c, p in pages.items()},
            "questions": {c: [texts.get(c, {}).get(f"question.{n}", q) for n, q in enumerate(brief.enquiry_questions, 1)] for c in brief.languages}}


def index_astro(spec: DesignSpec, code: str | None = None, photos: list[str] = (), action: tuple[str, str] | None = None, photo: bool = False, own: dict[str, str] | None = None, form: str | None = None) -> str:
    """One page. `code`: its language, for sites that are not English only. `photos`: one per service, or none.
    `action`: words and address of the main button when the owner gave them. `photo`: the hero shows one, so the drawing moves to About.
    `own`: {component: headline} of the owner's lists, right after the services; their facts are in site.json.
    `form`: headline of the enquiry form, right before the contact section."""
    lang = LANGUAGES[code] if code else None
    effects = {e.name for e in spec.effects}
    names = ["ParallaxHero" if s.kind.startswith("hero") and "parallax-hero" in effects else CATALOG[s.kind][0]
             for s in spec.sections]
    imports = "".join(f'import {n} from "../components/{n}.astro";\n' for n in dict.fromkeys([*names, *(own or {}), *["Enquiry"] * bool(form)]))
    tags, icons = [], list(dict.fromkeys(i.icon for s in spec.sections if s.kind.startswith("services") for i in s.items))[:4]
    # backgrounds alternate between the hero and the contact band; next to a plain hero the first one is tinted
    tinted = spec.hero_background == "plain" and "parallax-hero" not in effects
    background = "plain" if spec.hero_background == "dark" and not is_light(spec.style.palette.surface) else spec.hero_background
    art = f" art={_js(spec.artwork)}" if spec.artwork != "none" else ""
    services = next((s.kind for s in spec.sections if s.kind.startswith("services")), "")
    def add(part, title):
        nonlocal tinted
        tags.append(f"  <{part} headline={_js(title)}" + (f' lang="{code}"' if code else "") + (" tinted" if tinted else "") + " />\n")
        tinted = not tinted
    for s, name in zip(spec.sections, names):
        if form and s.kind == "contact":
            add("Enquiry", form)
        if s.items:
            items = [i.model_dump(exclude={"source"}) for i in s.items]
            if photos and s.kind.startswith("services"):
                items = [i | {"photo": x} for i, x in zip(items, photos)]
            props = f"headline={_js(s.headline)} body={_js(s.body)} items={{{json.dumps(items, ensure_ascii=False)}}}"
        elif s.kind == "testimonial":
            props = f"headline={_js(s.headline)}"
        else:
            props = f"headline={_js(s.headline)} body={_js(s.body)}"
        if name in ("HeroSplit", "HeroCentered", "HeroEditorial"):
            offers = [i.model_dump(include={"title", "icon"}) for s in spec.sections if s.kind.startswith("services") for i in s.items]
            props += f' background="{background}" ' + (f"services={{{json.dumps(offers, ensure_ascii=False)}}}" if name == "HeroEditorial" else f"icons={{{json.dumps(icons)}}}")
            props += "" if photo else art
        if s.kind == "about":
            props += (f' look="{ABOUT_LOOK[services]}"' if services in ABOUT_LOOK else "") + (art if photo else "")
        if s.kind.startswith("hero") and (action or lang):
            props += f" cta={_js(action[0])} href={_js(action[1])}" if action else f" cta={_js(lang.cta)}"
        if lang and s.kind == "footer":
            props += f" notice={_js(lang.error_notice)}"
        # one strong block per page: the contact band in the text colour, unless the hero is one or the page is dark
        strong_hero = background in ("brand", "dark") or "parallax-hero" in effects
        if s.kind == "contact" and not strong_hero and is_light(spec.style.palette.surface):
            props += " dark"
        elif not s.kind.startswith(("hero", "footer")):
            props += " tinted" if tinted else ""
            tinted = not tinted
        slot = ' slot="footer"' if s.kind == "footer" else ""
        tags.append(f"  <{name}{slot} {props} />\n")
        for part, title in (own or {}).items() if s.kind.startswith("services") else ():
            add(part, title)
    anchors = [a for s in spec.sections if (a := ANCHORS.get(s.kind))]
    if own and "services" in anchors:
        at = anchors.index("services") + 1
        anchors[at:at] = [x.lower() for x in own]
    return ("---\n// Generated from the approved DesignSpec by the assembler.\n"
            'import Layout from "../layouts/Layout.astro";\n' + imports + "---\n" + "<Layout" + (f' lang="{code}"' if code else "") + (" reveal" if "scroll-reveal" in effects else "") + f" sections={{{json.dumps(anchors)}}}>\n" + "".join(tags) + "</Layout>\n")


def store_endpoint(dsn: str | None) -> str | None:
    """Sentry/GlitchTip DSN -> store URL for the site's tiny error reporter. The URL ends up in page
    script, so it is rebuilt from validated parts rather than passed through."""
    if not dsn:
        return None
    u = urlsplit(dsn)
    m = re.fullmatch(r"(.*)/(\d+)", u.path)
    if u.scheme not in ("http", "https") or not re.fullmatch(r"[0-9a-zA-Z]+", u.username or "") or not m \
            or not re.fullmatch(r"[0-9a-zA-Z.-]+", u.hostname or "") or not re.fullmatch(r"[\w/-]*", m.group(1)):
        raise ValueError("error_dsn must look like https://<key>@<host>/<project id>")
    host = u.hostname + (f":{u.port}" if u.port else "")
    return f"{u.scheme}://{host}{m.group(1)}/api/{m.group(2)}/store/?sentry_version=7&sentry_key={u.username}"


def favicon(name: str, palette) -> str:
    """Company initial on the primary colour (surface-coloured letter: contrast is repaired for this pair)."""
    initial = html.escape((name.strip() or "?")[0].upper())
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
            f'<rect width="32" height="32" rx="6" fill="{palette.primary}"/>'
            f'<text x="16" y="23" font-family="Georgia, serif" font-size="20" text-anchor="middle" '
            f'fill="{palette.surface}">{initial}</text></svg>\n')


def assemble(brief: BrandBrief, spec: DesignSpec, site_dir: Path, template: Path = TEMPLATE,
             translations: dict[str, dict[str, str]] | None = None) -> Path:
    """translations: {code: strings} as approved, one per non-English language of the brief."""
    texts, codes = translations or {}, brief.languages
    if missing := [c for c in codes if c != "en" and c not in texts]:
        raise ValueError(f"no approved translation for: {', '.join(missing)}")
    site_dir = Path(site_dir)
    shutil.copytree(template, site_dir, ignore=shutil.ignore_patterns("node_modules", "dist", ".astro"),
                    dirs_exist_ok=True)
    src = site_dir / "src"
    (src / "styles" / "theme.css").write_text(tokens_to_theme(spec.style, codes, spec.hero_background == "brand"), encoding="utf-8", newline="\n")
    t = spec.style.typography
    media, photos = [Path(m).name for m in brief.media_paths], service_photos(brief, spec)
    site = {"company_name": brief.company_name, "description": brief.business_summary, "location": brief.location,
            "contact_details": brief.contact_details, "testimonials": brief.testimonials,
            "photo": media[0] if media else None,
            # what the hero and the services don't show; a single photo appears in both
            "gallery": [m for m in media[1:] if m not in photos] if len(media) > 1 else media,
            "projects": projects(brief, texts), "catalogue": catalogue(brief, texts), "enquiry": enquiry(brief, spec, texts), "register": register(brief, texts),
            "fonts": list(dict.fromkeys((t.heading, t.body))),
            "languages": [{"code": c, "href": "/" if n == 0 else f"/{c}/", "fonts": list(LANGUAGES[c].fonts or ()),
                           "description": texts.get(c, {}).get("description", brief.business_summary),
                           **LANGUAGES[c].model_dump(include={"native", "contact", "skip", "switcher", "menu_label", "more", "search", "enquiry"}),
                           "menu": LANGUAGES[c].menu | {"catalogue": LANGUAGES[c].lists[brief.catalogue_kind]}}
                          for n, c in enumerate(codes)],
            "error_report": store_endpoint(brief.error_dsn)}
    (src / "site.json").write_text(json.dumps(site, indent=2, ensure_ascii=False), encoding="utf-8", newline="\n")
    for n, c in enumerate(codes):
        action = (texts.get(c, {}).get("action", brief.action_label), brief.action_url) if brief.action_url else None
        own = {"Catalogue": LANGUAGES[c].lists[brief.catalogue_kind]} if brief.catalogue else {}
        own |= {"Projects": LANGUAGES[c].menu["projects"]} if brief.projects else {}
        own |= {"Register": LANGUAGES[c].menu["register"]} if brief.register_of_work else {}
        page = index_astro(translated(spec, texts[c]) if c != "en" else spec, None if codes == ["en"] else c, photos, action, bool(media), own,
                           LANGUAGES[c].enquiry["title"] if site["enquiry"] else None)
        (src / "pages" / ("index.astro" if n == 0 else f"{c}.astro")).write_text(page, encoding="utf-8", newline="\n")
    (site_dir / "public").mkdir(exist_ok=True)
    (site_dir / "public" / "favicon.svg").write_text(favicon(brief.company_name, spec.style.palette),
                                                     encoding="utf-8", newline="\n")
    import_assets(brief, site_dir)
    return site_dir


def installed(site_dir: Path) -> bool:
    """npm writes this list last: folders without it are an install that was cut off."""
    return (Path(site_dir) / "node_modules" / ".package-lock.json").is_file()


def build_site(site_dir: Path) -> tuple[bool, str]:
    """npm ci (first time only, from the template's lockfile) then astro build."""
    site_dir, log = Path(site_dir), ""
    if not installed(site_dir):
        r = run(["npm", "ci", "--no-audit", "--no-fund"], site_dir, timeout=600)
        if not r.ok:
            return False, r.output
        log = r.output
    r = run(["npm", "run", "build"], site_dir, timeout=300)
    return r.ok, log + r.output
