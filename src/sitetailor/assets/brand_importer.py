"""User-supplied logo/photos from the brief -> the site's src/assets (old-site import: not yet)."""
import shutil
from pathlib import Path

from sitetailor.schemas.brand_brief import BrandBrief

# Leading bytes of each image type Astro's <Image> handles; anything else is refused, not guessed at.
MAGIC = {".png": [b"\x89PNG"], ".jpg": [b"\xff\xd8\xff"], ".jpeg": [b"\xff\xd8\xff"],
         ".webp": [b"RIFF"], ".avif": [b"\x00\x00\x00"]}
MAX_BYTES = 15 * 2**20


def check_image(path: str, allow_svg=False) -> Path:
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"{path}: file not found")
    if p.stat().st_size > MAX_BYTES:
        raise ValueError(f"{path}: larger than {MAX_BYTES // 2**20} MB")
    head = p.read_bytes()[:256]
    ext = p.suffix.lower()
    ok = (allow_svg and ext == ".svg" and b"<svg" in head) or any(head.startswith(m) for m in MAGIC.get(ext, []))
    if not ok:
        raise ValueError(f"{path}: not a {'PNG/JPEG/WebP/AVIF/SVG' if allow_svg else 'PNG/JPEG/WebP/AVIF'} image")
    return p


def project_photo(project: int, photo: int, path: str) -> str:
    """Its name in the site: two projects may both have a front.jpg."""
    return f"_project-{project}-{photo}{Path(path).suffix.lower()}"


def item_photo(group: int, item: int, path: str) -> str:
    return f"_item-{group}-{item}{Path(path).suffix.lower()}"


def import_assets(brief: BrandBrief, site_dir: Path) -> None:
    """Photos -> src/assets/media (Gallery, ParallaxHero; those of projects and items under names of their own); logo -> src/assets/logo.<ext> (header)."""
    assets = Path(site_dir) / "src" / "assets"
    photos = [check_image(m) for m in brief.media_paths]  # check all before copying any
    work = {project_photo(n, k, m): check_image(m) for n, p in enumerate(brief.projects, 1) for k, m in enumerate(p.photos, 1)}
    work |= {item_photo(n, k, i.photo): check_image(i.photo) for n, g in enumerate(brief.catalogue, 1) for k, i in enumerate(g.items, 1) if i.photo}
    logo = check_image(brief.logo_path, allow_svg=True) if brief.logo_path else None
    if photos or work:
        (assets / "media").mkdir(parents=True, exist_ok=True)
        for name, p in [*((p.name, p) for p in photos), *work.items()]:
            shutil.copy2(p, assets / "media" / name)
    if logo:
        assets.mkdir(parents=True, exist_ok=True)
        shutil.copy2(logo, assets / f"logo{logo.suffix.lower()}")
