"""The saved folder must open with a double click: no server, no web address, any language page."""
import pytest
from playwright.sync_api import sync_playwright

from sitetailor.tools import browser
from sitetailor.tools.export import export

PAGE = """<!doctype html><title>t</title><link rel="stylesheet" href="/_astro/a.css"><a id="top" href="#main">x</a>
<a id="hi" href="/hi/">hi</a><a id="home" href="/">home</a><a id="out" href="https://example.org/">o</a><a id="tel" href="tel:+91">t</a>
<img src="/_astro/p.svg" srcset="/_astro/p.svg 480w, /_astro/p.svg 960w"><p>write href="/x" or src=/y</p>"""


def test_it_opens_from_disk_in_every_language_and_keeps_earlier_folders(tmp_path):
    dist = tmp_path / "run/dist"
    (dist / "_astro").mkdir(parents=True)
    (dist / "hi").mkdir()
    (dist / "index.html").write_text(PAGE, encoding="utf-8")
    (dist / "hi/index.html").write_text(PAGE.replace("write", "लिखें"), encoding="utf-8")
    (dist / "_astro/a.css").write_text("body{color:rgb(1,2,3);background:url(/_astro/p.svg)}", encoding="utf-8")
    (dist / "_astro/p.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"/>', encoding="utf-8")
    state = {"site_dir": str(tmp_path / "run"), "build_ok": True, "audit_passed": True, "unchecked": True,
             "brief": {"company_name": "Kesar", "languages": ["en", "hi"]}}
    folder = export(state, "kesar", tmp_path / "out")
    note = (folder / "READ ME FIRST.txt").read_text(encoding="utf-8")
    assert "before the latest changes" in note and "fluent reader" in note
    with sync_playwright() as p:
        b = browser.launch(p)
        page, failed = b.new_page(), []
        page.on("requestfailed", lambda r: failed.append(r.url))
        page.goto((folder / "site/index.html").as_uri())
        for _ in range(2):
            assert page.evaluate("getComputedStyle(document.body).color") == "rgb(1, 2, 3)"
            assert page.evaluate("document.querySelector('img').decode().then(() => true)")
            page.click("#hi")
            page.wait_for_url("**/hi/index.html")
        assert "लिखें" in page.inner_text("p")
        page.click("#home")
        page.wait_for_url("**/site/index.html")
        assert [page.get_attribute(f"#{i}", "href") for i in ("top", "out", "tel")] == ["#main", "https://example.org/", "tel:+91"]
        b.close()
    assert failed == []
    (folder / "site/index.html").write_text("mine", encoding="utf-8")
    assert export(state, "kesar", tmp_path / "out").name == "kesar-2" and (folder / "site/index.html").read_text(encoding="utf-8") == "mine"
    with pytest.raises(ValueError, match="no finished site"):
        export(state | {"build_ok": False}, "kesar", tmp_path / "out")
