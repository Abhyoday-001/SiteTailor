"""Blind pairwise rating: sides stay hidden from the page, votes land on the right arm."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from sitetailor.benchmarks import rate


@pytest.fixture
def bench(tmp_path):
    rows = []
    for bid in ("desai-kapoor", "smile-dental", "ledgerly", "codecamp-kids", "yoga-nest"):
        rows.append({"id": bid, "pipeline": {"rounds": 0}, "baseline": {"final": {}}})
        for arm, d in {"pipeline": "audit/round-0", "baseline": "baseline-audit"}.items():
            (tmp_path / bid / d).mkdir(parents=True)
            for view in ("desktop", "mobile"):
                (tmp_path / bid / d / f"{view}.png").write_bytes(f"{bid} {arm} {view}".encode())
    rows[-1]["baseline"] = {"error": "crashed"}
    (tmp_path / "results.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    srv = rate.server(tmp_path)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield tmp_path, f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()
    srv.server_close()


def _get(url):
    with urllib.request.urlopen(url, timeout=5) as r:
        return r.read()


def _vote(url, body, kind="application/json"):
    req = urllib.request.Request(url + "/vote", json.dumps(body).encode(), {"Content-Type": kind})
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status


def test_votes_land_on_the_arm_that_was_shown(bench):
    out, url = bench
    shown = json.loads(_get(url + "/pairs"))
    assert len(shown) == 3  # owner-photo brief and crashed baseline are left out
    assert all(set(p) == {"name", "about", "done"} for p in shown)  # nothing that reveals the side
    for n in range(3):
        assert _vote(url, {"n": n, "design": "left", "color": "right", "text": "same"}) == 200
    votes = rate._lines(out / "ratings.jsonl")
    for n, v in enumerate(votes):
        assert _get(f"{url}/shot/{n}/left/mobile").decode() == f"{v['id']} {v['design']} mobile"
        assert _get(f"{url}/shot/{n}/right/mobile").decode() == f"{v['id']} {v['color']} mobile"
        assert v["text"] == "same"
    assert all(p["done"] for p in json.loads(_get(url + "/pairs")))


@pytest.mark.parametrize("body,kind", [({"n": 9, "design": "left", "color": "left", "text": "left"}, "application/json"), ({"n": -1, "design": "left", "color": "left", "text": "left"}, "application/json"),
                                       ({"n": 0, "design": "left", "color": "left", "text": "pipeline"}, "application/json"), ({"n": 0, "design": "left", "color": "left"}, "application/json"),
                                       ({"n": 0, "design": "left", "color": "left", "text": "left"}, "text/plain")])
def test_bad_votes_are_refused(bench, body, kind):
    out, url = bench
    with pytest.raises(urllib.error.HTTPError, match="400"):
        _vote(url, body, kind)
    assert not (out / "ratings.jsonl").exists()


def test_unknown_paths_are_404(bench):
    for path in ("/shot/0/left/../../results.jsonl", "/shot/99/left/desktop", "/shot/-1/left/desktop", "/results.jsonl"):
        with pytest.raises(urllib.error.HTTPError, match="404"):
            _get(bench[1] + path)


def test_report_counts_the_last_vote_and_tests_significance():
    votes = [{"id": "a", "winner": "baseline"}] + [{"id": c, "winner": "pipeline"} for c in "abcdef"] + [{"id": "g", "winner": "same"}]
    r = rate.report(votes)
    assert "7 pairs rated: pipeline preferred 6, baseline preferred 0, both equally good 1" in r and "p = 0.031" in r
    assert "0 pairs" in rate.report([])


def test_aspects_are_scored_apart_and_old_votes_are_asked_again(bench):
    out, url = bench
    (out / "ratings.jsonl").write_text(json.dumps({"id": "ledgerly", "design": "pipeline", "color": "same"}) + "\n")
    assert not any(p["done"] for p in json.loads(_get(url + "/pairs")))
    votes = [{"id": "x", "winner": "baseline"}] + [{"id": i, "design": d, "color": c} for i, d, c in (
        ("a", "pipeline", "baseline"), ("b", "pipeline", "pipeline"), ("c", "same", "baseline"))]
    votes[-1]["text"] = votes[-2]["text"] = "pipeline"
    design, colour, text, both = rate.report(votes).splitlines()
    assert design.startswith("Design: 3 pairs rated: pipeline preferred 2, baseline preferred 0, both equally good 1")
    assert text.startswith("Text: 2 pairs rated: pipeline preferred 2")
    assert colour.startswith("Colour: 3 pairs rated: pipeline preferred 1, baseline preferred 2")
    assert both == "Better in everything: pipeline 1, baseline 0; each better in something: 2"


def test_a_named_run_shows_its_final_round_against_the_old_baselines(bench, tmp_path):
    base, _ = bench
    out = tmp_path / "benchmark-x"
    for r, text in ((0, b"first"), (2, b"final"), (3, b"lost")):
        d = out / "ledgerly" / f"audit/round-{r}"
        d.mkdir(parents=True)
        (d / "desktop.png").write_bytes(text)
    (out / "ledgerly/audit.json").write_text(json.dumps({"rounds": [{"round": 2, "result": "won"}, {"round": 3, "result": "lost"}]}))
    (out / "results.jsonl").write_text(json.dumps({"id": "ledgerly", "pipeline": {"rounds": 3}}))
    [pair] = rate.pairs(out, base)
    assert (rate._shots(pair, "pipeline", out, base) / "desktop.png").read_bytes() == b"final"
    assert (rate._shots(pair, "baseline", out, base) / "desktop.png").read_bytes() == b"ledgerly baseline desktop"


def test_judge_verdicts_land_on_the_right_arm_and_are_compared_with_blind_votes_only(bench):
    from sitetailor.benchmarks import judge
    out, _ = bench
    todo = judge.judged_pairs(out, out)
    answer = [{"n": n, "design": "left", "color": "right", "text": "same", "score_left": 7, "score_right": 4, "fix_left": "x", "fix_right": "y"} for n in (1, 2, 3)]
    rows = judge.save(out, out, f"Here it is:\n{json.dumps(answer)}")
    for p, r in zip(todo, rows, strict=True):
        assert r["design"] == p["left"] != r["color"] and r["text"] == "same" and r[f"score_{p['left']}"] == 7
    with pytest.raises(ValueError, match="each of the 3"):
        judge.save(out, out, json.dumps(answer[:2]))
    votes = [{k: r[k] for k in ("id", "design", "color", "text")} for r in rows]
    assert "Design: 3 of 3" in judge.agreement(votes, rows)
    assert "no pair" in judge.agreement([v | {"reviewed": True} for v in votes], rows)


def test_the_judges_verdict_is_shown_by_side_and_marks_the_vote(bench):
    out, _ = bench
    (out / "judge.jsonl").write_text(json.dumps({"id": "smile-dental", "design": "pipeline", "color": "same", "text": "baseline", "score_pipeline": 7, "score_baseline": 4, "reason": "left wins"}), encoding="utf-8")
    srv = rate.server(out)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"
    try:
        shown = json.loads(_get(url + "/pairs"))
        n, row = next((n, r) for n, r in enumerate(shown) if "judge" in r)
        assert b"smile-dental pipeline" in _get(f"{url}/shot/{n}/{row['judge']['design']}/desktop")
        assert row["scores"][row["judge"]["design"]] == 7 and "reason" not in row and sum("judge" in r for r in shown) == 1
        assert _vote(url, {"n": n, **row["judge"]}) == 200
    finally:
        srv.shutdown()
        srv.server_close()
    vote = rate._lines(out / "ratings.jsonl")[-1]
    assert (vote["design"], vote["color"], vote["text"], vote["reviewed"]) == ("pipeline", "same", "baseline", True)
