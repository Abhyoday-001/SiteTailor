"""Our pipeline against the site a real business already has (briefs_real.jsonl, only facts those sites state).

    python -m sitetailor.benchmarks.evaluator --live   # builds ours, captures theirs (visits their home pages)
    python -m sitetailor.benchmarks.live               # measurements side by side
    python -m sitetailor.benchmarks.rate --name real   # rate the pairs

briefs_real.jsonl ships with one made-up example: put your own in and do not commit them. The pages we build here are private test output: they carry other companies' names and must not be published.
"""
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

from sitetailor.tools.browser import VIEWPORTS, launch, serve

BRIEFS = Path(__file__).with_name("briefs_real.jsonl")
OUT = Path("workspaces/benchmark-real")
MEASURE = Path(__file__).with_name("measure.js")
ROWS = {"h1px": "headline px", "h1w": "headline weight", "nav": "menu links", "headings": "headings", "screens": "screens long",
        "strong": "% strong colour", "dark": "% dark", "pics": "% with large photos"}


def capture(url: str, out_dir: Path) -> dict:
    """Full-page screenshots at both sizes and the layout measurements of a page. A refusal is respected, not worked around."""
    out_dir.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = launch(p)
        try:
            for name, (w, h) in VIEWPORTS.items():
                page = browser.new_page(viewport={"width": w, "height": h})
                r = page.goto(url, wait_until="domcontentloaded", timeout=30000)
                if r and r.status >= 400:
                    raise RuntimeError(f"{url}: HTTP {r.status}")
                page.wait_for_timeout(1500)
                for y in range(0, min(page.evaluate("document.body.scrollHeight"), 14000), 700):  # lazy photos, reveals
                    page.evaluate(f"scrollTo(0, {y})")
                    page.wait_for_timeout(120)
                page.evaluate("scrollTo(0, 0)")
                page.wait_for_timeout(500)
                page.screenshot(path=str(out_dir / f"{name}.png"), full_page=True)
                page.close()
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(1500)
            return json.loads(page.evaluate(MEASURE.read_text(encoding="utf-8")))
        finally:
            browser.close()


def compare(out: Path) -> str:
    lines = []
    for r in (json.loads(x) for x in (out / "results.jsonl").read_text(encoding="utf-8").splitlines()):
        theirs, dist = r.get("baseline", {}).get("measured"), out / r["id"] / "site/dist"
        if not theirs or not dist.exists():
            lines.append(f"{r['id']}: nothing to compare ({r.get('baseline', {}).get('error') or r['pipeline'].get('error', 'no build')})")
            continue
        with serve(dist) as url:
            ours = capture(url, out / r["id"] / "measured")
        lines += [f"\n{r['id']}", "| | live site | ours |\n|---|---|---|", *(f"| {t} | {theirs.get(k)} | {ours.get(k)} |" for k, t in ROWS.items())]
    return "\n".join(lines)


if __name__ == "__main__":
    print(compare(OUT))
