"""The benchmark entry point must keep up with cli._stages (Dec 22: a changed return value broke it, untested)."""
import json
import sys

from sitetailor.benchmarks import evaluator


def test_named_run_measures_each_brief_once_without_the_baseline(tmp_path, monkeypatch, capsys):
    calls = []
    good = {"passed": True, "build": True, "issues": 0, "security_findings": 0}

    def pipeline(brief, run_dir, vram, refine_fn, critic):
        assert callable(refine_fn) and "design" in vram.models
        calls.append(run_dir.name)
        return {"first_pass": good, "final": good, "seconds": 1}
    monkeypatch.setattr(evaluator, "OUT", tmp_path / "benchmark")
    monkeypatch.setattr(evaluator, "run_pipeline", pipeline)
    monkeypatch.setattr(sys, "argv", ["evaluator", "--name", "x", "--limit", "2"])
    evaluator.main()
    evaluator.main()  # resumes: nothing left to do
    rows = [json.loads(r) for r in (tmp_path / "benchmark-x/results.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(calls) == 2 and [r["id"] for r in rows] == calls and "baseline" not in rows[0]


def test_owner_answers_go_to_both_arms(tmp_path, monkeypatch, capsys):
    seen = []
    good = {"passed": True, "build": True, "issues": 0, "security_findings": 0}
    monkeypatch.setattr(evaluator, "OUT", tmp_path / "benchmark")
    monkeypatch.setattr(evaluator, "run_pipeline", lambda brief, *a: seen.append(brief) or {"first_pass": good, "final": good, "seconds": 1})
    monkeypatch.setattr(evaluator, "run_baseline", lambda brief, *a: seen.append(brief) or {"final": good, "seconds": 1})
    monkeypatch.setattr(sys, "argv", ["evaluator", "--answers"])
    evaluator.main()
    rows = (tmp_path / "benchmark-answers/results.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(rows) == 25 and len(seen) == 50 and all(s.detail for b in seen for s in b.services)
    assert all(a.services == b.services and len(a.services) > 1 for a, b in zip(seen[::2], seen[1::2], strict=True))


def test_reused_baselines_are_copied_not_built_again(tmp_path, monkeypatch, capsys):
    good = {"passed": True, "build": True, "issues": 0, "security_findings": 0}
    old = tmp_path / "benchmark-old"
    for part in ("baseline", "baseline-audit"):
        (old / "fixit-home" / part).mkdir(parents=True)
        (old / "fixit-home" / part / "x.txt").write_text(part)
    (old / "results.jsonl").write_text(json.dumps({"id": "fixit-home", "baseline": {"final": good, "seconds": 5}}) + "\n")
    monkeypatch.setattr(evaluator, "OUT", tmp_path / "benchmark")
    monkeypatch.setattr(evaluator, "run_pipeline", lambda *a: {"first_pass": good, "final": good, "seconds": 1})
    monkeypatch.setattr(evaluator, "run_baseline", lambda *a: 1 / 0)
    monkeypatch.setattr(sys, "argv", ["evaluator", "--answers", "--name", "new", "--reuse", "old", "--only", "fixit-home"])
    evaluator.main()
    row = json.loads((tmp_path / "benchmark-new/results.jsonl").read_text(encoding="utf-8"))
    assert row["baseline"] == {"final": good, "seconds": 5}
    assert (tmp_path / "benchmark-new/fixit-home/baseline/x.txt").read_text() == "baseline"
    (old / "corner-bakery/baseline-audit").mkdir(parents=True)  # a live site is not visited again
    (old / "results.jsonl").write_text(json.dumps({"id": "corner-bakery", "baseline": {"final": good, "seconds": 5}}) + "\n")
    monkeypatch.setattr(evaluator, "run_live", lambda *a: 1 / 0)
    monkeypatch.setattr(sys, "argv", ["evaluator", "--live", "--name", "real-new", "--reuse", "old", "--only", "corner-bakery"])
    evaluator.main()
    assert json.loads((tmp_path / "benchmark-real-new/results.jsonl").read_text(encoding="utf-8"))["baseline"]["final"] == good
