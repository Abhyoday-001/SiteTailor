"""Before the design starts: ask the owner for what the brief leaves out. Fuller pages come from their facts and photos,
never from the model, which may not make any up. Every question can be skipped with Enter."""
from pathlib import Path

from sitetailor.assets.brand_importer import MAGIC, check_image
from sitetailor.schemas.brand_brief import BrandBrief


def _services(ask, say) -> list[dict]:
    say("\nYour services, one at a time (2 to 6). Each gets its own card on the page. Press Enter when done.")
    out = []
    while len(out) < 6:
        name = ask(f"  Service {len(out) + 1} > ").strip()
        if not name and len(out) == 1 and not (name := ask("  One is not enough for a section: add a second, or Enter to skip > ").strip()):
            return []
        if not name:
            break
        if len(name) < 2:
            say("  That name is too short.")
            continue
        out.append({"name": name, "detail": ask(f"  One sentence about {name}: what is it, or who is it for? > ").strip()})
    return out


def _photos(ask, say) -> list[str]:
    say("\nYour photos: 6 to 8 good ones make the biggest difference. The first by file name goes at the top of the page.")
    while text := ask("  Folder with the photos (Enter to skip) > ").strip().strip("\"'"):
        folder = Path(text)
        found = sorted(p for p in folder.iterdir() if p.suffix.lower() in MAGIC) if folder.is_dir() else []
        try:
            if found:
                return [str(check_image(str(p)).resolve()) for p in found]
            say(f"  No JPG, PNG, WebP or AVIF photos in {folder}.")
        except ValueError as e:
            say(f"  {e}")
    return []


def _quotes(ask, say) -> list[str]:
    say("\nReal customer reviews, word for word with the name, e.g.: Best cake in town - Asha P. Press Enter when done.")
    return list(iter(lambda: ask("  Review > ").strip(), ""))


def complete(brief: BrandBrief, ask=input, say=print) -> BrandBrief:
    """The brief with the owner's answers added; what the brief already has is not asked again."""
    answers = {}
    if not brief.services:
        answers["services"] = _services(ask, say)
    if not brief.about:
        answers["about"] = ask("\nTell us about your business in two or three sentences: who runs it, how you work, what customers like.\n"
                               "It is shown as you write it (Enter to skip) > ").strip() or None
    if not brief.media_paths:
        answers["media_paths"] = _photos(ask, say)
    if not brief.contact_details:
        answers["contact_details"] = ask("\nPhone, address and opening hours, as they should appear (Enter to skip) > ").strip() or None
    if not brief.testimonials:
        answers["testimonials"] = _quotes(ask, say)
    return BrandBrief(**{**brief.model_dump(), **answers})
