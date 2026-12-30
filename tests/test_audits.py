"""Browser checks, scanners, audit report, visual diff and the refinement loop."""
import shutil
import subprocess
from pathlib import Path

import pytest
from test_site_builder import BRIEF, SPEC

from sitetailor.graph.nodes import visual_diff
from sitetailor.graph.nodes.assembler import TEMPLATE, assemble, build_site
from sitetailor.graph.nodes.audit import audit
from sitetailor.graph.nodes.code_builder import apply_edits
from sitetailor.graph.nodes.refine import key, locate, refine
from sitetailor.graph.nodes.supervisor import PROTECTED
from sitetailor.schemas.scope_plan import EditBlock, ScopePlan
from sitetailor.tools import browser, scanners

BAD_PAGE = """<!doctype html><html lang="en"><head><title>t</title></head><body>
<main><section id="a"><h1>Hi</h1><img src="missing.png"><a href="#nowhere">x</a><a href="other.html">y</a>
<a href="https://example.com/">ext</a></section><section id="b"><h2>B</h2></section></main>
<footer>f</footer><script>console.error("boom")</script></body></html>"""


def _dist(tmp_path, html=BAD_PAGE):
    d = tmp_path / "dist"
    d.mkdir()
    (d / "index.html").write_text(html, encoding="utf-8")
    return d


def test_browser_reports_planted_problems(tmp_path):
    r = browser.inspect(_dist(tmp_path), tmp_path / "shots", fonts=["No Such Font"])
    assert any("boom" in e for e in r["console_errors"])
    assert any("missing.png" in f for f in r["failed_requests"])
    assert sorted(r["broken_links"]) == ["#nowhere: no element with this id", "other.html: HTTP 404"]
    assert r["external_links"] == ["https://example.com/"]
    assert r["missing_fonts"] == ["No Such Font"]
    assert [s["key"] for s in r["sections"]["desktop"]] == ["0:section#a", "1:section#b", "2:footer"]
    assert all(Path(p).stat().st_size > 1000 for p in r["screenshots"].values())


def test_every_language_page_is_checked(tmp_path):
    """A clean main page must not hide problems on another language's page."""
    good = '<!doctype html><html lang="en"><head><title>t</title></head><body><main><h1>Hi</h1><a href="/hi/">x</a></main></body></html>'
    dist = _dist(tmp_path, good)
    (dist / "hi").mkdir()
    (dist / "hi/index.html").write_text(BAD_PAGE, encoding="utf-8")
    r = browser.inspect(dist, tmp_path / "shots", on_page=scanners.axe, pages={"hi/": ["No Such Font"]})
    assert "#nowhere: no element with this id" in r["broken_links"] and r["missing_fonts"] == ["No Such Font"]
    assert not r["extra"]["desktop"] and any(v["id"] == "image-alt" for v in r["extra"]["hi-desktop"])
    assert list(r["screenshots"]) == ["desktop", "mobile", "hi-desktop", "hi-mobile"]
    assert key("axe image-alt (critical, hi-desktop): x") == key("axe image-alt (critical, mobile): x")
    lh = scanners.worst([("", {"scores": {"seo": 100}, "failing": []}), ("hi/", {"scores": {"seo": 80}, "failing": ["seo: y"]})])
    assert lh == {"scores": {"seo": 80}, "failing": ["seo: y (page hi/)"]}


def test_axe_counts_invisible_text_and_names_the_section(tmp_path):
    """axe files a 1:1 ratio (text in the background colour) under 'incomplete'; it must still fail."""
    page = ('<!doctype html><html lang="en"><head><title>t</title></head><body style="background:#f9f5f0">'
            '<main><section id="about"><h1>Hi</h1><p style="color:#f9f5f0">Hidden</p></section></main></body></html>')
    r = browser.inspect(_dist(tmp_path, page), tmp_path / "shots", on_page=scanners.axe)
    found = [v for v in r["extra"]["desktop"] if v["id"] == "color-contrast"]
    assert found and found[0]["targets"][0].endswith("in section #about")


# --- gates on a real built site (one build per module: copying node_modules is slow) -------------------




needs_node = pytest.mark.skipif(not (TEMPLATE / "node_modules").exists(), reason="template node_modules missing")

PLANTED = {  # file -> (search, replace): missing alt, low contrast, broken link, unsafe HTML
    "src/components/About.astro": ('<p class="text-lg max-w-prose">{body}</p>',
                                   ('<p class="text-lg max-w-prose">{body}</p>\n  <img src="/favicon.svg" width="32" height="32">\n'
                                   '  <p style="color:#eee">Pale</p>\n  <a href="#nowhere">More</a>\n  <div set:html={body} />')),
}


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    s = assemble(BRIEF, SPEC, tmp_path_factory.mktemp("built") / "site")
    shutil.copytree(TEMPLATE / "node_modules", s / "node_modules", symlinks=True)
    assert build_site(s)[0]
    return s


@needs_node
def test_clean_site_passes_every_gate(site, tmp_path):
    report, _page = audit(site, tmp_path / "shots")
    assert report.passed, report.issues()
    assert report.seo_a11y.notes[-2].startswith("lighthouse performance")
    assert set(report.screenshots) == {"desktop", "mobile"}


@needs_node
def test_planted_issues_are_found(site, tmp_path):
    old = {p: (site / p).read_text(encoding="utf-8") for p in PLANTED}
    try:
        for p, (a, b) in PLANTED.items():
            (site / p).write_text(old[p].replace(a, b), encoding="utf-8", newline="\n")
        assert build_site(site)[0]
        report, _ = audit(site, tmp_path / "shots", gates={"seo": False})
        issues = "\n".join(report.issues())
        for needle in ("axe image-alt", "axe color-contrast", "broken link #nowhere", "astro-set-html"):
            assert needle in issues, needle
        assert not report.passed
    finally:
        for p, text in old.items():
            (site / p).write_text(text, encoding="utf-8", newline="\n")
        build_site(site)


def test_visual_diff_flags_changes_outside_the_edited_section():
    sec = lambda key, h, bg="rgb(0, 0, 0)": {"key": key, "box": [0, 0, 1440, h], "bg": bg, "color": "c", "heading": "h"}
    champ = {"desktop": [sec("0:section", 500), sec("1:section#about", 400), sec("2:footer", 100)]}
    grew = {"desktop": [sec("0:section", 500), sec("1:section#about", 460), sec("2:footer", 100)]}
    assert visual_diff.compare(champ, grew, {1}).passed  # the edited section may change
    leak = {"desktop": [sec("0:section", 500, bg="rgb(9, 9, 9)"), sec("1:section#about", 460), sec("2:footer", 100)]}
    r = visual_diff.compare(champ, leak, {1})
    assert not r.passed and "0:section" in r.findings[0]
    assert visual_diff.compare(champ, leak, None).passed  # page-wide edits: changes are noted, not failed
    gone = {"desktop": champ["desktop"][:2]}
    assert not visual_diff.compare(champ, gone, None).passed


def test_visual_diff_fails_when_visible_text_disappears():
    sec = lambda text: {"key": "1:section#about", "box": [0, 0, 1440, 400], "bg": "b", "color": "c", "heading": "h",
                        "text": text}
    champ = {"mobile": [sec("Family recipes. More about us")]}
    assert visual_diff.compare(champ, {"mobile": [sec("Family recipes. More about us!")]}, {0}).passed
    r = visual_diff.compare(champ, {"mobile": [sec("Family recipes.")]}, None)  # even where changes are allowed
    assert not r.passed and "text removed: about more us" in r.findings[0]


def test_sections_for_maps_components_to_dom_order(tmp_path):
    (tmp_path / "src/pages").mkdir(parents=True)
    (tmp_path / "src/pages/index.astro").write_text(
        "---\nimport x\n---\n<Layout>\n  <HeroSplit a />\n  <Footer slot=\"footer\" />\n  <About b />\n</Layout>\n", encoding="utf-8")
    assert visual_diff.sections_for(tmp_path, ["src/components/About.astro"]) == {1}
    assert visual_diff.sections_for(tmp_path, ["src/components/Footer.astro"]) == {2}
    assert visual_diff.sections_for(tmp_path, ["src/pages/index.astro"]) is None


# --- refinement loop ------------------------------------------------------------------------------------


FIXES = {  # what a good patcher would do for each planted issue
    "image-alt": ('width="32" height="32">', 'width="32" height="32" alt="Kesar Bakehouse logo">'),
    "color-contrast": ('style="color:#eee"', 'class="text-ink"'),
    "#nowhere": ('href="#nowhere"', 'href="#contact"'),
    "set-html": ("<div set:html={body} />", "<div>{body}</div>"),
}
FAST = {"gates": {"seo": False, "npm_audit": False}}  # Lighthouse is covered above; keep the loop tests quick


def _edit(site, path, search, replace):
    scope = ScopePlan(allowed_paths=[path], protected_paths=PROTECTED)
    return apply_edits(site, scope, [EditBlock(path=path, search=search, replace=replace)])


def _snapshot(site):
    return {p: p.read_bytes() for p in sorted((site / "src").rglob("*")) if p.is_file()}


@pytest.fixture
def planted(site):
    old = {p: (site / p).read_text(encoding="utf-8") for p in PLANTED}
    for p, (a, b) in PLANTED.items():
        (site / p).write_text(old[p].replace(a, b), encoding="utf-8", newline="\n")
    assert build_site(site)[0]
    yield site
    for p, text in old.items():
        (site / p).write_text(text, encoding="utf-8", newline="\n")
    build_site(site)


def test_key_ignores_line_numbers_and_targets():
    assert key("security: ERROR astro-set-html: src/components/About.astro:9") == \
        key("security: ERROR astro-set-html: src/components/About.astro:12")
    assert key("seo_a11y: axe image-alt (critical, desktop): Images must have alt at img") == \
        key("seo_a11y: axe image-alt (critical, mobile): Images must have alt at section > img")


@needs_node
def test_loop_fixes_planted_issues_within_the_cap(planted, tmp_path):
    def patch(issue, failed):
        name = next(k for k in FIXES if k in issue)
        return _edit(planted, "src/components/About.astro", *FIXES[name]), ["src/components/About.astro"]

    report, log = refine(planted, tmp_path, patch=patch, build=build_site, cfg={"max_rounds": 6, **FAST})
    assert report.passed, report.issues()
    assert [e["result"] for e in log] == ["won"] * 4
    assert (tmp_path / "audit" / "round-4" / "desktop.png").exists()


@needs_node
def test_fix_by_deleting_content_loses(planted, tmp_path):
    """Seen in a real run: set:html 'fixed' by deleting it and the planted lines around it."""
    planted_lines = PLANTED["src/components/About.astro"][1].split("\n", 1)[1]
    before = _snapshot(planted)

    def delete(issue, failed):
        return _edit(planted, "src/components/About.astro", planted_lines, ""), ["src/components/About.astro"]

    _, log = refine(planted, tmp_path, patch=delete, build=build_site, cfg={"max_rounds": 1, **FAST})
    assert log[0]["result"] == "lost" and "text removed" in log[0]["reason"]
    assert _snapshot(planted) == before


@needs_node
def test_bad_patch_is_discarded_and_champion_unchanged(planted, tmp_path):
    before = _snapshot(planted)

    def bad(issue, failed):  # "fixes" nothing and restyles another section
        return _edit(planted, "src/components/HeroEditorial.astro", "<section", '<section style="background:#000"'), \
            ["src/components/HeroEditorial.astro"]

    report, log = refine(planted, tmp_path, patch=bad, build=build_site, cfg={"max_rounds": 6, **FAST})
    assert [e["result"] for e in log] == ["lost", "lost"]  # stops after 2 losses in a row
    assert all("issue still present" in e["reason"] for e in log)
    assert _snapshot(planted) == before
    assert not report.passed


# --- graph + config ---------------------------------------------------------------------------------------

def test_graph_runs_refine_after_build_and_saves_audit(tmp_path):
    import json
    import sqlite3

    from langgraph.checkpoint.sqlite import SqliteSaver
    from langgraph.types import Command

    from sitetailor.graph.workflow import build_graph
    from sitetailor.schemas.audit_report import AuditReport, GateResult

    def refine_fn(site_dir, run_dir):
        g = {n: GateResult(name=n, passed=n != "seo_a11y", findings=["axe image-alt"] if n == "seo_a11y" else [])
             for n in ("build", "security", "seo_a11y", "visual_diff")}
        return AuditReport(**g), [{"round": 1, "kind": "deterministic", "issue": "x", "result": "lost"}]

    conn = sqlite3.connect(tmp_path / "cp.sqlite", check_same_thread=False)
    g = build_graph(lambda b, f, p: SPEC, tmp_path / "run", SqliteSaver(conn), lambda s: (True, "built"),
                    refine_fn=refine_fn)
    cfg = {"configurable": {"thread_id": "r1"}}
    out = g.invoke({"brief": BRIEF.model_dump(), "revisions": []}, cfg)
    assert out["__interrupt__"][0].value.get("gate") != "site"  # the design gate still waits for a human
    gate = g.invoke(Command(resume={"action": "approve"}), cfg)["__interrupt__"][0].value
    assert gate["gate"] == "site" and gate["audit_passed"] is False
    assert gate["audit_issues"] == ["seo_a11y: axe image-alt"] and gate["refine_rounds"][0]["result"] == "lost"
    saved = json.loads((tmp_path / "run/audit.json").read_text(encoding="utf-8"))
    assert saved["report"]["seo_a11y"]["findings"] == ["axe image-alt"] and len(saved["rounds"]) == 1


def test_pipeline_config_cannot_turn_off_the_design_gate(tmp_path):
    from sitetailor.graph.workflow import load_pipeline

    cfg = load_pipeline()
    assert cfg["refinement"]["max_rounds"] >= 1 and cfg["gates"]["lighthouse_min_score"] == 90
    (tmp_path / "p.yaml").write_text("hitl:\n  design_approval: false\n", encoding="utf-8")
    with pytest.raises(ValueError, match="never bypassed"):
        load_pipeline(tmp_path / "p.yaml")


def test_round_cap_comes_from_config(tmp_path):
    from sitetailor.schemas.audit_report import AuditReport, GateResult

    def fake_audit(site_dir, out_dir, **kw):  # the issue never goes away -> every round loses
        ok = {n: GateResult(name=n, passed=True) for n in ("build", "security", "visual_diff")}
        return AuditReport(seo_a11y=GateResult(name="seo_a11y", passed=False, findings=["axe image-alt"]), **ok), \
            {"sections": {}}

    (tmp_path / "src/pages").mkdir(parents=True)
    (tmp_path / "src/pages/index.astro").write_text("---\n---\n<Layout>\n  <About />\n</Layout>\n", encoding="utf-8")
    for cap in (1, 3):
        _, log = refine(tmp_path, tmp_path / "run", patch=lambda i, f: ({}, ["src/components/About.astro"]),
                        build=lambda s: (True, ""), audit=fake_audit, cfg={"max_rounds": cap, "stop_after_losses": 99})
        assert len(log) == cap


# --- critic -----------------------------------------------------------------------------------------------

def test_critic_sees_only_screenshots_issue_and_rubric():
    from sitetailor.graph.nodes import critic

    calls = []

    def gen(prompt, system=None, schema=None, images=None):
        calls.append((prompt, system, images))
        return '{"issue": "Services cards touch each other on mobile"}'

    shots = {"desktop": "a/desktop.png", "mobile": "a/mobile.png"}
    assert critic.top_issue(gen, shots) == "Services cards touch each other on mobile"
    prompt, system, images = calls[0]
    assert images == ["a/desktop.png", "a/mobile.png"]
    assert "# Design critic rubric" in system and "Minimal edits" not in system  # critic skill only
    assert not any(t in prompt for t in (".astro", "class=", "{", "search", "replace"))


def test_judge_needs_both_orders_to_agree():
    from sitetailor.graph.nodes import critic

    a = {"desktop": "a/d.png", "mobile": "a/m.png"}
    b = {"desktop": "b/d.png", "mobile": "b/m.png"}

    def answers(*verdicts):
        it = iter(verdicts)
        return lambda prompt, system=None, schema=None, images=None: next(it)

    v = '{{"better": "{}", "worse_elsewhere": {}, "reason": "r"}}'
    assert critic.judge(answers(v.format("B", "false"), v.format("A", "false")), "gap", a, b)  # B wins both ways
    assert not critic.judge(answers(v.format("B", "false"), v.format("B", "false")), "gap", a, b)  # position bias
    assert not critic.judge(answers(v.format("B", "true"), v.format("A", "false")), "gap", a, b)  # worse elsewhere
    assert not critic.judge(answers("not json", v.format("A", "false")), "gap", a, b)


def test_judge_is_skipped_when_the_patch_changed_no_pixels(tmp_path):
    from sitetailor.schemas.audit_report import AuditReport, GateResult

    (tmp_path / "src/pages").mkdir(parents=True)
    (tmp_path / "src/pages/index.astro").write_text("---\n---\n<Layout>\n  <About />\n</Layout>\n", encoding="utf-8")

    def run(pixels):  # pixels(round dir name) -> what the screenshot file holds
        def fake_audit(site_dir, out_dir, **kw):
            shot = Path(out_dir) / "desktop.png"
            shot.parent.mkdir(parents=True, exist_ok=True)
            shot.write_bytes(pixels(Path(out_dir).name))
            gates = {n: GateResult(name=n, passed=True) for n in ("build", "security", "seo_a11y", "visual_diff")}
            return AuditReport(screenshots={"desktop": str(shot)}, **gates), {"sections": {}}

        judged = []
        _, log = refine(tmp_path, tmp_path / "run", patch=lambda i, f: ({}, ["src/components/About.astro"]),
                        build=lambda s: (True, ""), audit=fake_audit, cfg={"max_rounds": 1},
                        critic=(lambda shots, ignore: "Uneven spacing", lambda *a: judged.append(a) or True))
        return log[0], judged

    entry, judged = run(lambda name: b"same")
    assert entry["result"] == "lost" and "no visible change" in entry["reason"] and judged == []
    entry, judged = run(lambda name: name.encode())
    assert entry["result"] == "won" and len(judged) == 1


def test_design_issue_is_pinned_to_the_section_its_quote_names():
    # Real run: critic quoted the About heading, supervisor sent the fix to the hero and the patch was out of scope.
    page = {"sections": {"desktop": [{"key": "0:section", "text": "Fresh every morning"},
                                     {"key": "1:section#about", "text": "Family recipes baked simply\nPale"}]}}
    issue = "The red square in the 'Family recipes baked simply' section looks arbitrary."
    assert locate(issue, page) == issue + " (in section #about)"
    assert locate("Spacing feels cramped.", page) == "Spacing feels cramped."
    assert locate("The \"fresh every morning\" text", page).endswith("(in section the hero (first section))")


def test_lazy_photos_are_in_the_screenshot(tmp_path):
    def shot(name, img):
        (tmp_path / name).mkdir()
        (tmp_path / name / "p.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200"><rect width="200" '
                                               'height="200" fill="red"/></svg>', encoding="utf-8")
        (tmp_path / name / "index.html").write_text(f"<body style='margin:0'><div style='height:9000px'></div>{img}", encoding="utf-8")
        return Path(browser.inspect(tmp_path / name, tmp_path / f"{name}-out")["screenshots"]["desktop"]).read_bytes()
    lazy = shot("lazy", "<img src='p.svg' loading='lazy' width=200 height=200>")
    assert lazy == shot("eager", "<img src='p.svg' width=200 height=200>")
    assert lazy != shot("none", "<div style='width:200px;height:204px'></div>")


@pytest.mark.skipif(not shutil.which("semgrep") or not shutil.which("git"), reason="needs semgrep and git")
def test_semgrep_scans_a_site_ignored_by_the_repository_around_it(tmp_path):
    """workspaces/ is git-ignored: the scan must still read the site, and an empty scan is never a pass."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("workspaces/\n", encoding="utf-8")
    src = tmp_path / "workspaces/run/site/src"
    src.mkdir(parents=True)
    assert "no files" in scanners.semgrep(src.parent)[0]
    (src / "a.js").write_text("eval(x)\n", encoding="utf-8")
    assert [h.split(":")[0] for h in scanners.semgrep(src.parent)] == ["ERROR js-eval"]
