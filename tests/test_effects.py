"""Effects are the model's choice: empty by default, checked in code, assembled as components."""
import shutil
from pathlib import Path

import pytest
from test_audits import needs_node
from test_site_builder import BRIEF, SPEC

from sitetailor.assets.brand_importer import import_assets
from sitetailor.assets.ui_primitives import menu
from sitetailor.graph.nodes.assembler import (
    TEMPLATE,
    assemble,
    build_site,
    index_astro,
)
from sitetailor.graph.nodes.audit import audit
from sitetailor.schemas.design_spec import DesignSpec, design_problems, repair

PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")


def _spec(*effects):
    return DesignSpec(**{**SPEC.model_dump(), "effects": [{"name": n, "reason": r} for n, r in effects]})


def _photos(tmp_path, n=2):
    paths = []
    for i in range(n):
        p = tmp_path / f"kids-lab-{i}.png"
        p.write_bytes(PNG)
        paths.append(str(p))
    return BRIEF.model_copy(update={"media_paths": paths})


def test_no_effect_by_default():
    assert SPEC.effects == []
    assert "ParallaxHero" not in index_astro(SPEC) and "reveal" not in index_astro(SPEC)


def test_parallax_needs_the_owners_photos(tmp_path):
    spec = _spec(("parallax-hero", "Layers of fresh eggless bakery photos give the warm shop depth."))
    assert any("photos" in p for p in design_problems(spec, BRIEF))
    assert not any("effect" in p or "photos" in p for p in design_problems(spec, _photos(tmp_path)))


def test_at_most_one_effect(tmp_path):
    spec = _spec(("parallax-hero", "The eggless bakery photos get depth."), ("scroll-reveal", "The bakery story unfolds."))
    assert any("at most one effect" in p for p in design_problems(spec, _photos(tmp_path)))


def test_reason_must_be_about_this_brand(tmp_path):
    spec = _spec(("scroll-reveal", "It looks modern and engaging for users."))
    assert any("reason" in p for p in design_problems(spec, BRIEF))


def test_effect_with_a_weak_reason_is_dropped_not_re_asked():
    weak, good = ("scroll-reveal", "It looks modern and engaging for users."), ("scroll-reveal", "The bakery story unfolds.")
    fixed = repair(_spec(weak), BRIEF)
    assert fixed.effects == [] and not any("reason" in p for p in design_problems(fixed, BRIEF))
    assert repair(_spec(good), BRIEF).effects == _spec(good).effects


def test_menu_offers_parallax_only_with_photos(tmp_path):
    assert "parallax-hero" not in menu(BRIEF) and "scroll-reveal" in menu(BRIEF)
    assert "parallax-hero" in menu(_photos(tmp_path))


def test_assembler_swaps_in_effect_components():
    page = index_astro(_spec(("parallax-hero", "x")))
    assert "<ParallaxHero " in page and "<HeroSplit" not in page and "<HeroCentered" not in page
    assert "<Layout reveal " in index_astro(_spec(("scroll-reveal", "x")))


def test_importer_copies_valid_media_and_logo(tmp_path):
    brief = _photos(tmp_path, 1)
    logo = tmp_path / "logo.svg"
    logo.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>')
    brief = brief.model_copy(update={"logo_path": str(logo)})
    site = tmp_path / "site"
    import_assets(brief, site)
    assert (site / "src/assets/media/kids-lab-0.png").read_bytes() == PNG
    assert (site / "src/assets/logo.svg").exists()


@pytest.mark.parametrize("name,data", [("notes.txt", b"hello"), ("fake.png", b"not an image")])
def test_importer_rejects_non_images(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data)
    with pytest.raises(ValueError):
        import_assets(BRIEF.model_copy(update={"media_paths": [str(p)]}), tmp_path / "site")


def test_importer_rejects_missing_files(tmp_path):
    with pytest.raises(ValueError):
        import_assets(BRIEF.model_copy(update={"media_paths": [str(tmp_path / "nope.jpg")]}), tmp_path / "site")


@needs_node
def test_effect_site_builds_and_passes_every_gate(tmp_path):
    """Both effects at once (the checks allow one; this is the worst case) with the example photos and a logo."""
    media = Path(__file__).resolve().parents[1] / "examples" / "media"
    logo = tmp_path / "logo.svg"
    logo.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8"><circle cx="4" cy="4" r="4"/></svg>')
    brief = BRIEF.model_copy(update={"media_paths": [str(p) for p in sorted(media.glob("*.jpg"))], "logo_path": str(logo)})
    site = assemble(brief, _spec(("parallax-hero", "x"), ("scroll-reveal", "x")), tmp_path / "site")
    shutil.copytree(TEMPLATE / "node_modules", site / "node_modules", symlinks=True)
    ok, log = build_site(site)
    assert ok, log[-2000:]
    html = (site / "dist/index.html").read_text(encoding="utf-8")
    assert 'class="reveal"' in html and "px-back" in html and "prefers-reduced-motion" in "".join(
        p.read_text(encoding="utf-8") for p in (site / "dist").rglob("*.css"))
    report, _ = audit(site, tmp_path / "shots")
    assert report.passed, report.issues()
