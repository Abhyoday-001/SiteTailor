"""The font check: a spare font nobody needs is fine, a missing one is not."""
import pytest

from sitetailor.tools.browser import inspect

REAL = 'local("Arial"), local("Liberation Sans"), local("DejaVu Sans")'
PAGE = """<!doctype html><html lang="gu"><meta charset="utf-8"><title>x</title><style>
@font-face {{ font-family: Brand; src: {real}; unicode-range: {range}; }}
@font-face {{ font-family: Spare; src: {spare}; unicode-range: U+A80-AFF; }}
body, h1 {{ font-family: Brand, Spare, sans-serif; }}</style><h1>Kesar \u0aa8\u0aae\u0ab8\u0acd\u0aa4\u0ac7</h1></html>"""


@pytest.mark.parametrize("letters,spare,missing", [
    ("U+0-FF, U+A80-AFF", REAL, []),  # the brand font has Gujarati: a real design, Dec 29
    ("U+0-FF", REAL, []),
    ("U+0-FF", 'local("No such font")', ["Spare"])])
def test_only_a_font_that_was_needed_is_missing(tmp_path, letters, spare, missing):
    (tmp_path / "index.html").write_text(PAGE.format(real=REAL, range=letters, spare=spare), encoding="utf-8")
    assert inspect(tmp_path, tmp_path / "shots", fonts=["Spare"])["missing_fonts"] == missing
