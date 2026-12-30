"""Real businesses against their current sites. Offline: a local page stands in for the live one."""
import json
import sys

import pytest

from sitetailor.assets.brand_importer import check_image
from sitetailor.benchmarks import evaluator, live, rate
from sitetailor.schemas.brand_brief import BrandBrief
from sitetailor.tools.browser import serve

GOOD = {"passed": True, "build": True, "issues": 0, "security_findings": 0}


def test_the_example_brief_is_valid_and_names_a_live_site():
    rows = [json.loads(x) for x in live.BRIEFS.read_text(encoding="utf-8").splitlines()]
    assert [r["id"] for r in rows] == ["corner-bakery"]  # made up: real businesses stay out of the repository
    for r in rows:
        assert r.pop("id") and r.pop("live_url").startswith("https://")
        assert BrandBrief(**r).contact_details


def test_live_run_captures_measures_compares_and_can_be_rated(tmp_path, monkeypatch):
    (tmp_path / "live").mkdir()
    (tmp_path / "live/index.html").write_text("<h1 style='margin-top:90px;font-size:60px;font-weight:700'>Their headline</h1><p>Some text</p>", encoding="utf-8")
    out = tmp_path / "benchmark-real"

    def pipeline(brief, run_dir, *a):
        dist = run_dir / "site/dist"
        dist.mkdir(parents=True)
        (dist / "index.html").write_text("<h1 style='margin-top:90px;font-size:40px;font-weight:400'>Our headline</h1>", encoding="utf-8")
        return {"first_pass": GOOD, "final": GOOD, "seconds": 1}
    monkeypatch.setattr(evaluator, "OUT", tmp_path / "benchmark")
    monkeypatch.setattr(evaluator, "run_pipeline", pipeline)
    monkeypatch.setattr(sys, "argv", ["evaluator", "--live", "--limit", "1"])
    with serve(tmp_path / "live") as url:
        real = evaluator.run_live
        monkeypatch.setattr(evaluator, "run_live", lambda _, run_dir: real(url, run_dir))
        evaluator.main()
        with pytest.raises(RuntimeError, match="404"):
            live.capture(url + "missing", tmp_path / "x")
    table = live.compare(out)
    assert "| headline px | 60 | 40 |" in table and "| headline weight | 700 | 400 |" in table
    [pair] = rate.pairs(out, out)  # owner photos are fine here: the live site has them too
    assert (rate._shots(pair, "baseline", out, out) / "mobile.png").exists()


def test_photo_check_still_refuses_other_files(tmp_path):
    (tmp_path / "a.webp").write_text("<html>", encoding="utf-8")
    with pytest.raises(ValueError):
        check_image(str(tmp_path / "a.webp"))
