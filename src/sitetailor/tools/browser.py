"""Playwright checks on a built site: screenshots, console errors, failed requests, broken links, fonts, section boxes."""
import functools
import http.server
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urljoin, urlparse

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

VIEWPORTS = {"desktop": (1440, 900), "mobile": (390, 844)}

# Each top-level section (children of <main>, plus the footer): box, colours and its heading's size.
_SECTIONS_JS = """() => [...document.querySelectorAll('main > *, body > footer')].map((el, i) => {
  const r = el.getBoundingClientRect(), s = getComputedStyle(el), h = el.querySelector('h1,h2,h3');
  const hs = h && getComputedStyle(h);
  return {key: `${i}:${el.tagName.toLowerCase()}${el.id ? '#' + el.id : ''}`,
          box: [r.x, r.y + scrollY, r.width, r.height].map(Math.round),
          bg: s.backgroundColor, color: s.color, text: el.innerText,
          heading: hs ? [hs.fontSize, hs.fontFamily, hs.color].join(' | ') : ''};
})"""

_LINKS_JS = "() => [...document.querySelectorAll('a[href]')].map(a => a.getAttribute('href'))"

# fonts.check() is true when no face is declared at all, so look for a declared face that loaded.
# A spare font behind one that has the script's letters itself (Poppins has Hindi, Noto Sans Gujarati has Gujarati) is never needed.
_FONTS_JS = r"""async (families) => { await document.fonts.ready;
  const names = (e) => getComputedStyle(e).fontFamily.split(',').map(f => f.trim().replace(/["']/g, ''));
  const ok = new Set([...document.fonts].filter(f => f.status === 'loaded').map(f => f.family.replace(/["']/g, '')));
  const letter = document.body.innerText.match(/(?!\p{Script=Latin})\p{L}/u)?.[0];
  const before = (f) => [...document.querySelectorAll('body, h1, h2')].flatMap(e => names(e).slice(0, Math.max(0, names(e).indexOf(f))));
  const missing = [];
  for (const f of families.filter(f => !ok.has(f))) {
    let spare = false;
    for (const g of letter ? before(f).filter(g => ok.has(g)) : []) spare ||= (await document.fonts.load(`16px "${g}"`, letter)).length > 0;
    if (!spare) missing.push(f);
  }
  return missing; }"""


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


class _Server(http.server.ThreadingHTTPServer):
    request_queue_size = 128  # default 5: Chrome was refused a photo on a page with many

    def handle_error(self, request, client_address):
        if not issubclass(sys.exc_info()[0], ConnectionError):  # browsers drop keep-alive sockets; that's not an error
            super().handle_error(request, client_address)


@contextmanager
def serve(root: Path):
    """Serve a built site (dist/) on 127.0.0.1 at a free port; yields the base URL."""
    httpd = _Server(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(root)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}/"
    finally:
        httpd.shutdown()
        httpd.server_close()


def launch(p):
    """Installed Chrome in a fresh temporary profile (no extra download); Playwright's own Chromium as fallback."""
    try:
        return p.chromium.launch(channel="chrome")
    except PlaywrightError:  # Chrome not installed
        return p.chromium.launch()


def _broken_links(page, base: str, hrefs: list[str]) -> tuple[list[str], list[str]]:
    """(broken internal links, external links). External links are listed, never fetched."""
    broken, external = [], []
    for href in dict.fromkeys(hrefs):
        if href.startswith(("mailto:", "tel:")):
            continue
        url = urljoin(base, href)
        if urlparse(url).netloc != urlparse(base).netloc:
            external.append(href)
        elif urlparse(url).path == urlparse(base).path and (href.startswith("#") or urlparse(url).fragment):
            frag = urlparse(url).fragment
            if frag and not page.evaluate("id => !!document.getElementById(id)", frag):
                broken.append(f"{href}: no element with this id")
        elif (r := page.request.get(url)).status >= 400:
            broken.append(f"{href}: HTTP {r.status}")
        elif (frag := urlparse(url).fragment) and f'id="{frag}"' not in r.text():  # a section of another page
            broken.append(f"{href}: no element with this id")
    return broken, external


def inspect(dist: Path, out_dir: Path, fonts: list[str] = (), on_page=None, pages: dict[str, list[str]] | None = None) -> dict:
    """Load the site at each viewport. pages = {"hi/": fonts it must load}: further pages, reported as "hi-desktop" etc. on_page(page) may add results (e.g. axe); returned under 'extra'."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {"console_errors": [], "failed_requests": [], "broken_links": [], "external_links": [],
              "missing_fonts": [], "screenshots": {}, "sections": {}, "extra": {}}
    with serve(Path(dist)) as base, sync_playwright() as p:
        browser = launch(p)
        try:
            for path, families, viewport in [(p, f, v) for p, f in {"": fonts, **(pages or {})}.items() for v in VIEWPORTS]:
                (w, h), name = VIEWPORTS[viewport], (f"{path.strip('/').replace('/', '-')}-" if path else "") + viewport
                page = browser.new_page(viewport={"width": w, "height": h}, reduced_motion="reduce")  # the finished page, not a moment of its motion
                page.on("console", lambda m: m.type == "error" and report["console_errors"].append(
                    f"{m.text} ({m.location.get('url', '')})"))
                page.on("pageerror", lambda e: report["console_errors"].append(str(e)))
                page.on("requestfailed", lambda r: report["failed_requests"].append(f"{r.url}: {r.failure}"))
                page.on("response", lambda r: r.status >= 400 and report["failed_requests"].append(f"{r.url}: HTTP {r.status}"))
                page.goto(base + path, wait_until="load")  # networkidle waited ~8 s per page for nothing
                page.evaluate("document.fonts.ready.then(() => true)")  # fonts in place before the screenshot
                if viewport == "desktop":  # page-level checks once
                    broken, external = _broken_links(page, base + path, page.evaluate(_LINKS_JS))
                    report["broken_links"] += broken
                    report["external_links"] += external
                    report["missing_fonts"] += page.evaluate(_FONTS_JS, list(families))
                # lazy photos below the fold would be blank in the screenshot the critic and the raters see
                page.evaluate("Promise.all([...document.images].map(i => { i.loading = 'eager'; return i.decode().catch(() => {}) })).then(() => true)")
                shot = out_dir / f"{name}.png"
                page.screenshot(path=str(shot), full_page=True)
                report["screenshots"][name] = str(shot)
                report["sections"][name] = page.evaluate(_SECTIONS_JS)
                if on_page:
                    report["extra"][name] = on_page(page)
                page.close()
        finally:
            browser.close()
    for k in ("console_errors", "failed_requests", "external_links", "missing_fonts"):
        report[k] = list(dict.fromkeys(report[k]))  # same error at both viewports -> once
    return report
