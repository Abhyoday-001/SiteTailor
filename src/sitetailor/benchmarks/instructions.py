"""How many real client instructions does the local model carry out, without breaking anything else?

    python -m sitetailor.benchmarks.instructions --site workspaces/<run_id>/site --name instructions

Each request starts from the same finished site (a copy) and goes through the normal change request path
(graph/nodes/changes.py) and a build. Code then looks at the page in a browser: is it done, and is the rest unharmed?
"""
import argparse
import json
import shutil
import time
from pathlib import Path

from sitetailor.graph.nodes.assembler import build_site
from sitetailor.graph.nodes.changes import customise
from sitetailor.graph.nodes.code_builder import build_edits
from sitetailor.graph.nodes.supervisor import plan_scope
from sitetailor.tools import browser, scanners

# What the checks need to know about the page. Sections are named by id; the first is "hero", the figures strip has no id and is "numbers".
PROBE = r"""() => {
  const st = (e) => getComputedStyle(e), px = (e) => e ? parseFloat(st(e).fontSize) : 0, words = (e) => e ? e.innerText.replace(/\s+/g, ' ').trim() : '';
  const box = (e) => { const r = e.getBoundingClientRect(); return { x: r.x, y: r.y + scrollY, w: r.width, h: r.height }; };
  const light = (e) => { for (; e; e = e.parentElement) { const c = st(e).backgroundColor.match(/[\d.]+/g).map(Number);
    if (c.length < 4 || c[3] > 0.5) return st(e).backgroundColor.startsWith('ok') || st(e).backgroundColor.startsWith('color') ? c[0] * (c[0] <= 1 ? 1 : 0.01) : (c[0] + c[1] + c[2]) / 765; } return 1; };
  const sections = [...document.querySelectorAll('main > section')].map((s, i) => { const h = s.querySelector('h2'), list = [...s.querySelectorAll('ul > li')];
    return { key: !i ? 'hero' : s.id || (s.querySelector('h2.sr-only') ? 'numbers' : 'new-' + i), text: words(s), light: light(s), y: box(s).y, title: words(h), titleSize: px(h), titleAlign: h && st(h).textAlign,
      bodySize: px(s.querySelector('p')), detailSize: px(s.querySelector('li p')), pad: s.firstElementChild ? parseFloat(st(s.firstElementChild).paddingTop) + parseFloat(st(s.firstElementChild).paddingBottom) : 0,
      round: Math.max(0, ...[...s.querySelectorAll('img')].flatMap((m) => [m, m.parentElement, m.parentElement.parentElement]).map((e) => parseFloat(st(e).borderRadius) || 0)), links: [...s.querySelectorAll('a')].map((a) => [words(a), a.getAttribute('href')]),
      photos: [...s.querySelectorAll('img')].filter((m) => box(m).w > 0).map((m) => ({ ...box(m), near: words(m.closest('figure') || m.parentElement) })),
      items: list.map((l) => ({ ...box(l), photo: l.querySelector('img') && box(l.querySelector('img')).x, words: l.querySelector('h3') && box(l.querySelector('h3')).x })),
      columns: Math.max(...[...s.querySelectorAll('*')].map((e) => parseInt(st(e).columnCount) || 0), 0),
      strip: [...s.querySelectorAll('*')].some((e) => /auto|scroll/.test(st(e).overflowX) && e.scrollWidth > e.clientWidth + 20) }; });
  const h1 = document.querySelectorAll('h1'), head = document.querySelector('header');
  return { sections, order: sections.map((s) => s.key), h1: words(h1[0]), h1Size: px(h1[0]), h1Count: h1.length, header: words(head), headLinks: [...head.querySelectorAll('a')].map((a) => [words(a), a.getAttribute('href')]), page: words(document.body), underlined: [...head.querySelectorAll('nav a')].every((a) => st(a).textDecorationLine === 'underline'), stuck: ['sticky', 'fixed'].includes(st(head).position),
    footer: words(document.querySelector('footer')), overflow: document.documentElement.scrollWidth > innerWidth + 1 }; }"""

# A photo shown large in front of the page after a click on the first gallery photo.
OPENS = r"""async () => { const m = document.querySelector('#gallery img'); if (!m) return false; m.scrollIntoView(); (m.closest('a, button, label, summary') || m).click();
  await new Promise((r) => setTimeout(r, 600));
  return [...document.querySelectorAll('img')].some((i) => { const r = i.getBoundingClientRect(); if (r.width < 600 && r.height < 500 || r.bottom < 0 || r.top > innerHeight || getComputedStyle(i).visibility === 'hidden') return false;
    for (let e = i; e; e = e.parentElement) if (e.tagName === 'DIALOG' && e.open || getComputedStyle(e).position === 'fixed') return true; return false; }); }"""


def _gap(s):
    return s["items"][1]["y"] - s["items"][0]["y"] - s["items"][0]["h"]


def _after(order, a, b):
    return a in order and b in order and order.index(b) == order.index(a) + 1


STEPS = ["Drawing", "Stone selection", "Carving", "Assembly on site"]
# (level, request, sections it may change, check(before, after)); before/after: PROBE at desktop, plus "s" by section, "phone", "opens"
INSTRUCTIONS = [
    ("words", 'Change the main headline to "Temples carved by hand for three generations".', {"hero"}, lambda b, a: a["h1"].rstrip(".") == "Temples carved by hand for three generations"),
    ("words", 'Change the heading above the services to "Our work in stone".', {"services"}, lambda b, a: a["s"]["services"]["title"].rstrip(".") == "Our work in stone"),
    ("words", 'The button on the big photo at the top should say "Talk to us".', {"hero"}, lambda b, a: any(t == "Talk to us" for t, _ in a["s"]["hero"]["links"])),
    ("words", 'In the contact section, replace the sentence under the heading with "Call us or send a WhatsApp message to talk about your temple."', {"contact"},
     lambda b, a: "Call us or send a WhatsApp message to talk about your temple." in a["s"]["contact"]["text"]),
    ("style", "Make the main headline a bit smaller.", {"hero"}, lambda b, a: 24 <= a["h1Size"] < b["h1Size"]),
    ("style", "Make the heading of the photo gallery larger.", {"gallery"}, lambda b, a: a["s"]["gallery"]["titleSize"] > b["s"]["gallery"]["titleSize"]),
    ("style", "Centre the heading of the services section.", {"services"}, lambda b, a: a["s"]["services"]["titleAlign"] == "center"),
    ("style", "Give the About section a dark background with light text.", {"about"}, lambda b, a: a["s"]["about"]["light"] < 0.35),
    ("style", "Put more empty space between the services.", {"services"}, lambda b, a: _gap(a["s"]["services"]) > _gap(b["s"]["services"]) + 7),
    ("style", "Show the About text in larger letters.", {"about"}, lambda b, a: a["s"]["about"]["bodySize"] > b["s"]["about"]["bodySize"]),
    ("layout", "Move the photo gallery up, directly under the top section.", {"gallery", "header"}, lambda b, a: _after(a["order"], "hero", "gallery")),
    ("layout", "Remove the strip with the big numbers.", {"numbers"}, lambda b, a: "numbers" not in a["order"] and b["s"]["numbers"]["text"] not in a["page"]),
    ("layout", "Show the gallery photos in three columns on a computer.", {"gallery"}, lambda b, a: a["s"]["gallery"]["columns"] == 3),
    ("layout", "Keep the top bar with the menu visible while people scroll down.", set(), lambda b, a: a["stuck"]),
    ("layout", 'Add a second button next to the one at the top that says "See our services" and jumps to the services.', {"hero", "header"}, lambda b, a: ["See our services", "#services"] in a["s"]["hero"]["links"] + a["headLinks"]),
    ("layout", "In the services section, put every photo on the left and its text on the right, not alternating.", {"services"},
     lambda b, a: all(i["photo"] is not None and i["photo"] < i["words"] for i in a["s"]["services"]["items"])),
    ("premium", "Write the name of each photo under it in the gallery.", {"gallery"}, lambda b, a: all(len(p["near"].split()) > 1 for p in a["s"]["gallery"]["photos"])),
    ("premium", f'Add a new section after the services called "How we build a temple" with four numbered steps: {", ".join(STEPS)}.', set(),
     lambda b, a: any("How we build a temple" in s["title"] and all(x in s["text"] for x in STEPS) for s in a["sections"])),
    ("premium", "When someone clicks a photo in the gallery, open it large in front of the page.", {"gallery"}, lambda b, a: a["opens"] and not b["opens"]),
    ("premium", "On phones, show the gallery as a row of photos that people swipe sideways.", {"gallery"}, lambda b, a: a["phone"]["s"]["gallery"]["strip"] and not a["phone"]["overflow"]),
    ("premium", "Let the big photo at the top start at the very top of the page, with the menu bar lying over it.", {"hero"}, lambda b, a: a["s"]["hero"]["y"] <= 1),
    ("premium", "Put one of our photos next to the About text.", {"about"}, lambda b, a: len(a["s"]["about"]["photos"]) > 0),
]

# Written on Dec 27 before the changes in code existed (7g.2), so they show what the list of changes does for new wording.
# The first set guided that work and flatters it.
FRESH = [
    ("words", 'The title over the photos should be "Temples we have built".', {"gallery"}, lambda b, a: a["s"]["gallery"]["title"].rstrip(".") == "Temples we have built"),
    ("words", 'Rename "Artificial Mountain Temples" to "Mountain temples".', {"services"}, lambda b, a: "Mountain temples" in a["s"]["services"]["text"] and "Artificial Mountain Temples" not in a["s"]["services"]["text"]),
    ("words", 'Under the main headline I want this sentence: "We design, carve and raise stone temples from Siddhpur."', {"hero"},
     lambda b, a: "We design, carve and raise stone temples from Siddhpur." in a["s"]["hero"]["text"]),
    ("style", "The part with the contact details is too dark, make it light.", {"contact"}, lambda b, a: a["s"]["contact"]["light"] > 0.7),
    ("style", "I can hardly read the texts under the service names, make them bigger.", {"services"}, lambda b, a: a["s"]["services"]["detailSize"] > b["s"]["services"]["detailSize"]),
    ("style", "Too much empty space above and below the About part.", {"about"}, lambda b, a: a["s"]["about"]["pad"] < b["s"]["about"]["pad"] - 15),
    ("layout", "People should see what we do before they read about us.", {"services", "about", "header"}, lambda b, a: a["order"].index("services") < a["order"].index("about")),
    ("layout", "I don't need the About section, take it out.", {"about", "header"}, lambda b, a: "about" not in a["order"]),
    ("layout", "Put the contact details right after the services.", {"contact"}, lambda b, a: _after(a["order"], "services", "contact")),
    ("premium", "Visitors want to see the pictures of the temples full size when they tap one.", {"gallery"}, lambda b, a: a["opens"] and not b["opens"]),
    ("premium", 'Show how we work as three steps before the photos: "Visit the site", "Draw the plan", "Carve and build". Call it "How we work".', set(),
     lambda b, a: any("How we work" in s["title"] and all(x in s["text"] for x in ("Visit the site", "Draw the plan", "Carve and build")) for s in a["sections"])),
    ("premium", "Under every temple photo people should read which temple it is.", {"gallery"}, lambda b, a: all(len(p["near"].split()) > 1 for p in a["s"]["gallery"]["photos"])),
    ("other", "Give the photos in the gallery round corners.", {"gallery"}, lambda b, a: a["s"]["gallery"]["round"] >= 12),
    ("other", "Make the word Contact in the top bar say Call the workshop.", {"header"}, lambda b, a: "Call the workshop" in a["header"]),
]
# Written on Dec 28 before the choosing was changed: FRESH had shown its faults by then and no longer counts as unseen.
UNSEEN = [
    ("words", 'The main title is wrong, it should read "Stone temples, made in Siddhpur".', {"hero"}, lambda b, a: a["h1"].rstrip(".") == "Stone temples, made in Siddhpur"),
    ("words", 'Write "What we build" above the list of services instead of what is there now.', {"services"}, lambda b, a: a["s"]["services"]["title"].rstrip(".") == "What we build"),
    ("style", "The big title at the top shouts at people, tone it down.", {"hero"}, lambda b, a: 24 <= a["h1Size"] < b["h1Size"]),
    ("style", "Give the gallery a black background so the photos stand out.", {"gallery"}, lambda b, a: a["s"]["gallery"]["light"] < 0.35),
    ("style", "The services are squeezed together, give them some air.", {"services"}, lambda b, a: _gap(a["s"]["services"]) > _gap(b["s"]["services"]) + 7),
    ("layout", "Let visitors see the photos before the services.", {"gallery", "services", "header"}, lambda b, a: a["order"].index("gallery") < a["order"].index("services")),
    ("layout", "Nobody cares about the numbers, drop them.", {"numbers"}, lambda b, a: "numbers" not in a["order"] and b["s"]["numbers"]["text"] not in a["page"]),
    ("layout", "When I scroll, the menu disappears. It should stay.", set(), lambda b, a: a["stuck"]),
    ("premium", "Could the About part have a picture of one of our temples?", {"about"}, lambda b, a: len(a["s"]["about"]["photos"]) > 0),
    ("premium", 'Next to the call button I also want one that takes people to the photos: "See photos".', {"hero"}, lambda b, a: ["See photos", "#gallery"] in a["s"]["hero"]["links"]),
    ("premium", "On my phone it takes forever to scroll past the photos, let me swipe through them instead.", {"gallery"}, lambda b, a: a["phone"]["s"]["gallery"]["strip"] and not a["phone"]["overflow"]),
    ("other", "Underline the links in the menu.", set(), lambda b, a: a["underlined"]),
]
# Written on Dec 28 after UNSEEN was used, before the model was shown the options it picks from; mostly what went wrong until then.
UNSEEN2 = [
    ("words", 'Put "Talk to our family" as the heading of the contact part.', {"contact"}, lambda b, a: a["s"]["contact"]["title"].rstrip(".") == "Talk to our family"),
    ("style", 'The words "Our work" could be a lot bigger.', {"services"}, lambda b, a: a["s"]["services"]["titleSize"] > b["s"]["services"]["titleSize"]),
    ("style", "My father has weak eyes, the story about our family is printed too small for him.", {"about"}, lambda b, a: a["s"]["about"]["bodySize"] > b["s"]["about"]["bodySize"]),
    ("style", "Put the title of the About part in the middle.", {"about"}, lambda b, a: a["s"]["about"]["titleAlign"] == "center"),
    ("style", "The services part should be dark like the contact part.", {"services"}, lambda b, a: a["s"]["services"]["light"] < 0.35),
    ("style", "There is a big hole above and below the photos, close it a little.", {"gallery"}, lambda b, a: a["s"]["gallery"]["pad"] < b["s"]["gallery"]["pad"] - 15),
    ("layout", "Four photos next to each other in the gallery, please.", {"gallery"}, lambda b, a: a["s"]["gallery"]["columns"] == 4),
    ("layout", "The contact details should come before the photos.", {"contact", "gallery"}, lambda b, a: a["order"].index("contact") < a["order"].index("gallery")),
    ("premium", "I want captions with the temple names below the pictures.", {"gallery"}, lambda b, a: all(len(p["near"].split()) > 1 for p in a["s"]["gallery"]["photos"])),
    ("premium", "Nothing happens when I click on a photo. It should get big.", {"gallery"}, lambda b, a: a["opens"] and not b["opens"]),
    ("premium", "The menu should float on top of the first picture instead of sitting above it.", {"hero"}, lambda b, a: a["s"]["hero"]["y"] <= 1),
    ("other", "Give the pictures of the services round corners.", {"services"}, lambda b, a: a["s"]["services"]["round"] >= 12),
]
SETS = {"first": INSTRUCTIONS, "fresh": FRESH, "unseen": UNSEEN, "unseen2": UNSEEN2}


def look(dist: Path, shot: Path | None = None) -> dict:
    """The built page as the checks see it: desktop, phone, after a click on a photo, accessibility and console errors."""
    from playwright.sync_api import sync_playwright

    errors: list[str] = []
    with browser.serve(dist) as url, sync_playwright() as p:
        b = browser.launch(p)
        page = b.new_page(viewport={"width": 1280, "height": 900}, reduced_motion="reduce")
        page.on("pageerror", lambda e: errors.append(str(e)[:200]))
        page.goto(url, wait_until="networkidle")
        out = page.evaluate(PROBE)
        out["axe"] = sorted({v["id"] for v in scanners.axe(page)})
        if shot:
            page.screenshot(path=str(shot), full_page=True)
        page.set_viewport_size({"width": 375, "height": 812})
        out["phone"] = page.evaluate(PROBE)
        page.set_viewport_size({"width": 1280, "height": 900})
        out["opens"] = page.evaluate(OPENS)
        b.close()
    for x in (out, out["phone"]):
        x["s"] = {s["key"]: s for s in x["sections"]}
    return out | {"errors": errors}


def damage(b: dict, a: dict, may_change: set[str]) -> list[str]:
    """What got worse outside the request: other sections' words, order and colour, accessibility, errors, phone width."""
    out = [f"{k} section is gone" for k in b["s"] if k not in a["s"] and k not in may_change]
    for k in b["s"].keys() & a["s"].keys() - may_change:
        out += [f"{k}: {what} changed" for what in ("text", "titleSize") if b["s"][k][what] != a["s"][k][what]]
        if abs(b["s"][k]["light"] - a["s"][k]["light"]) > 0.3:
            out.append(f"{k}: background changed")
    same = [k for k in b["order"] if k in a["s"] and k not in may_change]
    if same != [k for k in a["order"] if k in b["s"] and k not in may_change]:
        out.append("section order changed")
    out += [f"{k} changed" for k in ("header", "footer") if k not in may_change and b[k] != a[k]]
    out += [f"accessibility: {x}" for x in a["axe"] if x not in b["axe"]] + [f"error: {e}" for e in a["errors"]]
    if a["h1Count"] != 1:
        out.append(f"{a['h1Count']} main headlines")
    if a["phone"]["overflow"] and not b["phone"]["overflow"]:
        out.append("page is wider than a phone")
    return out


def table(rows: list[dict]) -> str:
    lines = ["| Level | Requests | Done | Done, nothing else harmed |", "|---|---|---|---|"]
    for level in [*dict.fromkeys(r["level"] for r in rows), None]:
        x = [r for r in rows if level in (None, r["level"])]
        lines.append(f"| {level or 'all'} | {len(x)} | {sum(r['done'] for r in x)} | {sum(r['done'] and not r['damage'] for r in x)} |")
    return "\n".join(lines)


def main():
    from sitetailor import cli

    ap = argparse.ArgumentParser()
    ap.add_argument("--site", type=Path, required=True, help="a finished site folder; it is copied, never changed")
    ap.add_argument("--name", default="instructions")
    ap.add_argument("--set", choices=SETS, default="first")
    ap.add_argument("--code-edits", action="store_true", help="the way before that list existed: the model edits the code for every request")
    ap.add_argument("--repeat", type=int, default=1, help="tries per request; a small model does not always answer the same")
    ap.add_argument("--model", default="config/models.yaml", metavar="NAME", help="an Ollama model for every role, instead of the settings file")
    a = ap.parse_args()
    out = Path("workspaces") / f"benchmark-{a.name}"
    site, clean = out / "site", out / "src-before"
    if not site.exists():
        shutil.copytree(a.site, site, symlinks=True)
        shutil.copytree(site / "src", clean)
    results = out / "results.jsonl"
    rows = [json.loads(x) for x in results.read_text(encoding="utf-8").splitlines()] if results.exists() else []

    def reset():
        shutil.rmtree(site / "src")
        shutil.copytree(clean, site / "src")

    reset()
    ok, log = build_site(site)
    assert ok, log[-800:]
    before = look(site / "dist", out / "before.png")
    vram = cli._vram(a.model, out)
    for n, (level, request, may_change, check) in enumerate(SETS[a.set], 1):
        assert not check(before, before), f"already true before the change: {request}"
        for t in range(1, a.repeat + 1):
            if any((r["n"], r["try"]) == (n, t) for r in rows):
                continue  # resumable
            reset()
            row, start = {"n": n, "try": t, "level": level, "request": request, "done": False, "damage": [], "files": []}, time.time()
            try:
                with vram.stage("customise", "coder") as generate:
                    old, row["said"] = (build_edits(generate, request, site, plan_scope(generate, request, site)), "") if a.code_edits else customise(generate, request, site)
                row["files"] = list(old)
                ok, log = build_site(site)
                if ok:
                    after = look(site / "dist", out / f"{n:02}-{t}.png")
                    row["damage"] = damage(before, after, may_change)
                    row["done"] = bool(check(before, after))
                else:
                    row["why"] = "build failed: " + log[-300:]
            except Exception as e:  # noqa: BLE001 (a request the model cannot do is a result, not a crash)
                row["why"] = f"{type(e).__name__}: {e}"[:400]
            row["seconds"] = round(time.time() - start, 1)
            shutil.copytree(site / "src", out / "after" / f"{n:02}-{t}", dirs_exist_ok=True, ignore=shutil.ignore_patterns("assets"))
            rows.append(row)
            with open(results, "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            print(f"{n:02}.{t} {'done' if row['done'] else 'NOT done'} {row['damage'] or ''} {row.get('why', '')[:160]} [{row.get('said', '')[:120]}] | {request}", flush=True)
    reset()
    (out / "summary.md").write_text(table(rows) + "\n", encoding="utf-8")
    print(table(rows))


if __name__ == "__main__":
    main()
