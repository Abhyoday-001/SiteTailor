"""Blind pairwise design rating by a person (docs/benchmark-protocol.md): pipeline vs single-prompt baseline.

    python -m sitetailor.benchmarks.rate            # opens the rating page (local only, resumable)
    python -m sitetailor.benchmarks.rate --report   # scores; look only when you have finished rating
    ... --name 7b                                       # rate the pipeline run in workspaces/benchmark-7b instead

Every pair gets three answers: design, colour and text. Older votes have fewer: they still score, and the pair is asked again.
If the run has a judge.jsonl (benchmarks/judge.py), its verdicts are filled in for the person to accept or change;
such votes are marked "reviewed", because they are not blind opinions.
Which side is which stays on the server: the page only knows "left" and "right". Votes go to ratings.jsonl.
Briefs with owner photos are left out (the baseline was never given the photos), except against live sites.
"""
import argparse
import json
import random
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from math import comb
from pathlib import Path

from sitetailor.benchmarks.evaluator import BRIEFS, OUT

PAGE = Path(__file__).with_name("rate.html")
ASPECTS = {"design": "Design", "color": "Colour", "text": "Text"}


def _lines(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


def _shots(pair: dict, arm: str, out: Path, base: Path) -> Path:
    if arm == "baseline":
        return base / pair["id"] / "baseline-audit"
    audit, final = out / pair["id"] / "audit.json", 0  # the finished site = last round that won, else the first build
    if audit.exists():
        final = max([r["round"] for r in json.loads(audit.read_text(encoding="utf-8"))["rounds"] if r["result"] == "won"], default=0)
    return out / pair["id"] / f"audit/round-{final}"


def pairs(out: Path = OUT, base: Path | None = None) -> list[dict]:
    """Comparable pairs in a fixed random order; `left` is the arm shown on the left."""
    briefs, found = {b["id"]: b for b in _lines(BRIEFS) + _lines(BRIEFS.with_name("briefs_real.jsonl"))}, []
    has_baseline = {r["id"] for r in _lines((base or out) / "results.jsonl") if "error" not in r.get("baseline", {"error": 1})}
    for r in sorted(_lines(out / "results.jsonl"), key=lambda r: r["id"]):
        b, p = briefs.get(r["id"]), r.get("pipeline", {})
        if b and (not b.get("media_paths") or b.get("live_url")) and p and "error" not in p and r["id"] in has_baseline:
            found.append({"id": b["id"], "name": b["company_name"], "about": b["business_summary"]})
    rng = random.Random(out.name)  # another run gets other sides, so remembering the last rating does not help
    rng.shuffle(found)
    lefts = [("pipeline", "baseline")[i % 2] for i in range(len(found))]  # balanced, so a side habit cancels out
    rng.shuffle(lefts)
    return [{**p, "left": left} for p, left in zip(found, lefts, strict=True)]


def report(votes: list[dict]) -> str:
    """Each aspect apart, and how often one arm won them all. Runs rated before that have one overall answer."""
    new = {v["id"]: v for v in votes if "design" in v}
    if not new:
        return _score({v["id"]: v["winner"] for v in votes})
    picks = [{v[a] for a in ASPECTS if a in v} for v in new.values()]
    lines = [f"{label}: {_score(votes)}" for a, label in ASPECTS.items() if (votes := {k: v[a] for k, v in new.items() if a in v})]
    return "\n".join([*lines, (f"Better in everything: pipeline {picks.count({'pipeline'})}, baseline {picks.count({'baseline'})}; "
                              f"each better in something: {sum(p >= {'pipeline', 'baseline'} for p in picks)}")])


def _score(last: dict[str, str]) -> str:
    """Two-sided sign test on the non-ties."""
    n = {w: list(last.values()).count(w) for w in ("pipeline", "baseline", "same")}
    decided = n["pipeline"] + n["baseline"]
    tail = sum(comb(decided, k) for k in range(max(n["pipeline"], n["baseline"]), decided + 1)) / 2**decided
    return (f"{len(last)} pairs rated: pipeline preferred {n['pipeline']}, baseline preferred {n['baseline']}, "
            f"both equally good {n['same']} (sign test p = {min(1, 2 * tail):.3f}, one rater)")


def server(out: Path = OUT, port: int = 0, base: Path | None = None) -> HTTPServer:
    base = base or out
    todo, ratings = pairs(out, base), out / "ratings.jsonl"
    verdicts = {v["id"]: v for v in _lines(out / "judge.jsonl")}

    class Handler(BaseHTTPRequestHandler):
        def _send(self, body: bytes, kind: str, status: int = 200):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/":
                return self._send(PAGE.read_bytes(), "text/html; charset=utf-8")
            if self.path == "/pairs":
                done = {v["id"] for v in _lines(ratings) if all(a in v for a in ASPECTS)}
                rows = [{"name": p["name"], "about": p["about"], "done": p["id"] in done} for p in todo]
                for p, row in zip(todo, rows, strict=True):
                    if v := verdicts.get(p["id"]):  # as sides; the reason is left out, it names the judge's own sides
                        row["judge"] = {a: "same" if v[a] == "same" else "left" if v[a] == p["left"] else "right" for a in ASPECTS}
                        row["scores"] = {s: v.get(f"score_{_arm(p, s)}") for s in ("left", "right")}
                return self._send(json.dumps(rows).encode(), "application/json")
            try:  # /shot/<n>/<left|right>/<desktop|mobile>; only known values reach the file system
                _, shot, n, side, view = self.path.split("/")
                pair = todo[int(n)]
                if shot != "shot" or side not in ("left", "right") or view not in ("desktop", "mobile") or int(n) < 0:
                    raise ValueError(self.path)
            except (ValueError, IndexError):
                return self._send(b"not found", "text/plain", 404)
            return self._send((_shots(pair, _arm(pair, side), out, base) / f"{view}.png").read_bytes(), "image/png")

        def do_POST(self):
            try:  # requiring JSON makes other websites' cross-origin posts fail the browser's preflight
                # read before refusing: Windows aborts the connection when a body is left unread
                body = self.rfile.read(min(int(self.headers["Content-Length"]), 1000))
                if self.path != "/vote" or self.headers.get("Content-Type") != "application/json":
                    raise ValueError("not a vote")
                vote = json.loads(body)
                n, sides = vote["n"], {a: vote[a] for a in ASPECTS}
                if type(n) is not int or not 0 <= n < len(todo) or any(s not in ("left", "right", "same") for s in sides.values()):
                    raise ValueError("bad vote")
            except (ValueError, KeyError, TypeError):
                return self._send(b"bad vote", "text/plain", 400)
            pair = todo[n]
            row = {"id": pair["id"], **{a: s if s == "same" else _arm(pair, s) for a, s in sides.items()}, "left": pair["left"],
                   "at": time.strftime("%Y-%m-%dT%H:%M:%S")} | ({"reviewed": True} if pair["id"] in verdicts else {})
            with open(ratings, "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            return self._send(b"{}", "application/json")

        def log_message(self, *a):  # quiet
            pass

    return HTTPServer(("127.0.0.1", port), Handler)


def _arm(pair: dict, side: str) -> str:
    return pair["left"] if side == "left" else ({"pipeline", "baseline"} - {pair["left"]}).pop()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--report", action="store_true", help="print the scores and exit")
    ap.add_argument("--name", help="pipeline run to rate: workspaces/benchmark-<name>, against the same baselines")
    a = ap.parse_args()
    out = OUT.with_name(f"{OUT.name}-{a.name}") if a.name else OUT
    if not (out / "results.jsonl").exists():
        ap.error(f"no results in {out}")
    if a.report:
        return print(report(_lines(out / "ratings.jsonl")))
    own = any("baseline" in r for r in _lines(out / "results.jsonl"))  # live-site runs bring their own other side
    srv = server(out, port=8765, base=out if own else OUT)
    url = f"http://127.0.0.1:{srv.server_port}/"
    print(f"Rate the pairs at {url} (Ctrl+C to stop; votes are saved as you go)", flush=True)
    webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
