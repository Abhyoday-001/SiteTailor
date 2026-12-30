"""Pre-edit scope plan: which files a change may touch. The model picks; code decides what is allowed."""
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError, create_model

from sitetailor.assets.ui_primitives import CATALOG
from sitetailor.schemas.scope_plan import ScopePlan
from sitetailor.schemas.translation import LANGUAGES

# Facts (site.json), approved tokens (theme.css) and build config are never edited by a model.
PROTECTED = ["package.json", "package-lock.json", "astro.config.mjs", "scripts/check-astro.mjs",
             "src/site.json", "src/styles/theme.css", "src/looks.json", "src/styles/looks.css"]
USES = {v[0]: v[2] for v in CATALOG.values()} | {"Projects": "cards or list of the owner's finished projects", "Register": "table of all the owner's work, with search", "Enquiry": "form that opens the visitor's e-mail or WhatsApp", "Catalogue": "the owner's menu, catalogue or price list"}

SYSTEM = """You plan a small change to an Astro one-page site. Pick the fewest files (1-3) that must change
to make the owner's request. Section text lives in src/pages/index.astro; layout and styling of a section
live in its component (headings, spacing, colours of that section). Answer only with JSON matching the schema."""


def editable(site_dir: Path) -> dict[str, str]:
    """path -> one-line description, for the files a model may be allowed to edit."""
    site_dir = Path(site_dir)
    page = (site_dir / "src/pages/index.astro").read_text(encoding="utf-8")
    out = {"src/pages/index.astro": "the page: section order and all section text",
           "src/layouts/Layout.astro": "page shell: head, header bar, skip link"}
    out |= {f"src/pages/{f.name}": f"the same page in {LANGUAGES[f.stem].name}: its section text"
            for f in sorted((site_dir / "src/pages").glob("*.astro")) if f.stem in LANGUAGES}
    # global.css is site-wide: a real run sent "make the services heading larger" there instead of the component
    for f in sorted((site_dir / "src/components").glob("*.astro")):
        if f"<{f.stem}" in page:  # only sections on this page
            out[f"src/components/{f.name}"] = f"{f.stem} section: {USES.get(f.stem, '')}"
    return out


def plan_scope(generate, request: str, site_dir: Path, max_tries=2) -> ScopePlan:
    files = editable(site_dir)
    choice = create_model("Choice", paths=(list[Literal[tuple(files)]], Field(min_length=1, max_length=3)))
    prompt = f"Owner's request: {request}\n\nFiles:\n" + "\n".join(f"- {p}: {d}" for p, d in files.items())
    for _ in range(max_tries):
        try:
            paths = choice.model_validate_json(generate(prompt, system=SYSTEM, schema=choice.model_json_schema())).paths
            return ScopePlan(allowed_paths=list(dict.fromkeys(paths)), protected_paths=PROTECTED,
                             impact_checks=["npm run build", "one h1 on the page"])
        except ValidationError as e:
            prompt += f"\n\nYour previous answer was invalid ({e.errors()[0]['msg']}); pick paths from the list."
    raise ValueError("supervisor could not pick files for this request")
