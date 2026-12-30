"""Sheets for the blind design judge (.claude/agents/site-judge.md), and how far its verdicts match a person's.

    python -m sitetailor.benchmarks.judge --name 7f --sheets          # pairs as pictures + words, sides mixed anew
    python -m sitetailor.benchmarks.judge --name 7f --save answer.json  # verdicts -> judge.jsonl, shown by rate.py for review
    python -m sitetailor.benchmarks.judge --name 7e --agreement       # judge against the person's own votes

A development tool: the judge is a stronger model outside the pipeline, which itself stays local.
"""
import argparse
import html
import json
import random
import re
from collections import Counter
from pathlib import Path

from sitetailor.benchmarks.evaluator import OUT
from sitetailor.benchmarks.rate import ASPECTS, _arm, _lines, _shots, pairs

SIDES = ("left", "right", "same")


def judged_pairs(out: Path, base: Path) -> list[dict]:
    """The rating pairs with sides of their own, so a verdict never gives the rating page's sides away."""
    rng, found = random.Random(f"judge {out.name}"), pairs(out, base)
    lefts = [("pipeline", "baseline")[i % 2] for i in range(len(found))]
    rng.shuffle(lefts)
    return [{**p, "left": left} for p, left in zip(found, lefts, strict=True)]


def page_words(path: Path) -> str:
    if not path.exists():
        return "(words not saved; read them in the picture)"
    t = re.sub(r"<(script|style|svg|head)\b.*?</\1>", " ", path.read_text(encoding="utf-8", errors="replace"), flags=re.DOTALL | re.IGNORECASE)
    t = re.sub(r"</?(p|h\d|li|section|div|a|blockquote|br|footer|nav)\b[^>]*>", "\n", t, flags=re.IGNORECASE)
    lines = (" ".join(x.split()) for x in html.unescape(re.sub(r"<[^>]+>", " ", t)).splitlines())
    return "\n".join(x for x in lines if x)[:5000]


def sheets(out: Path, base: Path) -> Path:
    from playwright.sync_api import sync_playwright

    folder = out / "judge-sheets"
    folder.mkdir(exist_ok=True)
    words = {"pipeline": lambda i: out / i / "site/dist/index.html", "baseline": lambda i: base / i / "baseline/dist/index.html"}
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1500, "height": 1900})
        blank = folder / "sheet.html"
        for n, pair in enumerate(judged_pairs(out, base), 1):
            arms = [_arm(pair, side) for side in SIDES[:2]]
            blank.write_text('<body style="margin:0;background:#777;display:grid;grid-template-columns:1fr 1fr;gap:12px;align-items:start">' + "".join(
                f'<img style="width:100%" src="{(_shots(pair, a, out, base) / "desktop.png").resolve().as_uri()}">' for a in arms), encoding="utf-8")
            page.goto(blank.resolve().as_uri(), wait_until="load")
            page.screenshot(path=str(folder / f"{n:02}.png"))
            text = "\n\n".join(f"=== {side} page ===\n{page_words(words[a](pair['id']))}" for side, a in zip(SIDES, arms))
            (folder / f"{n:02}.txt").write_text(f"{pair['name']}: {pair['about']}\n\n{text}\n", encoding="utf-8")
        browser.close()
        blank.unlink()
    return folder


def save(out: Path, base: Path, answer: str) -> list[dict]:
    """The judge's answer, checked and turned from sides into arms."""
    todo, rows = judged_pairs(out, base), json.loads(answer[answer.index("["):answer.rindex("]") + 1])
    if sorted(r["n"] for r in rows) != list(range(1, len(todo) + 1)):
        raise ValueError(f"need one verdict for each of the {len(todo)} pairs")
    done = []
    for r in sorted(rows, key=lambda r: r["n"]):
        if any(r[a] not in SIDES for a in ASPECTS):
            raise ValueError(f"pair {r['n']}: answers must be left, right or same")
        pair = todo[r["n"] - 1]
        row = {"id": pair["id"], **{a: r[a] if r[a] == "same" else _arm(pair, r[a]) for a in ASPECTS}, "reason": str(r.get("reason", ""))}
        for side in SIDES[:2]:
            row |= {f"{k}_{_arm(pair, side)}": r.get(f"{k}_{side}") for k in ("score", "fix")}
        done.append(row)
    (out / "judge.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in done), encoding="utf-8")
    return done


def agreement(votes: list[dict], verdicts: list[dict]) -> str:
    """Per aspect: same answer, against always giving the person's commonest answer; and only where both picked a side."""
    person, judge, lines = {v["id"]: v for v in votes if not v.get("reviewed")}, {v["id"]: v for v in verdicts}, []
    for a, label in ASPECTS.items():
        both = [(person[i][a], judge[i][a]) for i in person.keys() & judge.keys() if a in person[i]]
        if both:
            sided = [x == y for x, y in both if "same" not in (x, y)]
            lines.append(f"{label}: {sum(x == y for x, y in both)} of {len(both)} the same answer "
                         f"(always '{Counter(x for x, _ in both).most_common(1)[0][0]}' would get {Counter(x for x, _ in both).most_common(1)[0][1]}); "
                         f"where both picked a side, {sum(sided)} of {len(sided)}")
    return "\n".join(lines) or "no pair has both a blind vote and a verdict"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--name", required=True, help="the run in workspaces/benchmark-<name>")
    do = ap.add_mutually_exclusive_group(required=True)
    do.add_argument("--sheets", action="store_true")
    do.add_argument("--save", type=Path, metavar="ANSWER")
    do.add_argument("--agreement", action="store_true")
    a = ap.parse_args()
    out = OUT.with_name(f"{OUT.name}-{a.name}")
    base = out if any("baseline" in r for r in _lines(out / "results.jsonl")) else OUT  # live-site runs bring their own other side
    if a.sheets:
        print(sheets(out, base))
    elif a.save:
        print(f"{len(save(out, base, a.save.read_text(encoding='utf-8')))} verdicts saved")
    else:
        print(agreement(_lines(out / "ratings.jsonl"), _lines(out / "judge.jsonl")))


if __name__ == "__main__":
    main()
