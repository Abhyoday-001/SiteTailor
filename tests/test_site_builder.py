import json
import os
import re
import shutil
import sqlite3
import sys
from pathlib import Path
from typing import get_args

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from sitetailor.assets.ui_primitives import CATALOG
from sitetailor.graph.nodes import assembler
from sitetailor.graph.nodes.assembler import (
    TEMPLATE,
    assemble,
    index_astro,
    tokens_to_theme,
)
from sitetailor.graph.nodes.code_builder import EditError, apply_edits, build_edits
from sitetailor.graph.nodes.supervisor import PROTECTED, plan_scope
from sitetailor.graph.workflow import build_graph, reopen
from sitetailor.schemas.audit_report import AuditReport, GateResult
from sitetailor.schemas.brand_brief import BrandBrief
from sitetailor.schemas.design_spec import DesignSpec, Item, Section, SectionKind
from sitetailor.schemas.scope_plan import EditBlock, ScopePlan
from sitetailor.tools.runner import RunResult, run

BRIEF = BrandBrief(company_name="Kesar Bakehouse", business_summary="Family-run eggless bakery.",
                   location="Navrangpura, Ahmedabad", theme="warm")
SPEC = DesignSpec(rationale="Warm and homely.", style={"palette": {"surface": "#FDFBF7", "ink": "#2C241F", "primary": "#8C4A12",
                          "accent": "#8B5A2B", "muted": "#7A6A5C"},
              "typography": {"heading": "Playfair Display", "body": "Lora", "scale_ratio": 1.25},
              "radius_px": 6, "spacing_unit_px": 8}, sections=[
        {"kind": "hero-editorial", "headline": 'Baked "fresh" {daily}', "body": "Eggless cakes, khari and nankhatai </script> from our kitchen."},
        {"kind": "about", "headline": "A family kitchen", "body": "We bake the recipes we grew up with, every single morning."},
        {"kind": "services-grid", "headline": "What we bake", "body": "Everything is eggless and baked in-house.",
         "items": ["Custom eggless cakes", "Nankhatai and khari", "Fresh sourdough"]},
        {"kind": "contact", "headline": "Visit us", "body": "Drop by the shop for chai and a slice of cake."},
        {"kind": "footer", "headline": "Kesar Bakehouse", "body": "Family-run bakery."},
    ])


def test_tokens_to_theme_resets_defaults_and_maps_tokens():
    css = tokens_to_theme(SPEC.style)
    for reset in ("--color-*: initial;", "--font-*: initial;", "--text-*: initial;", "--radius-*: initial;"):
        assert reset in css
    assert "--color-primary: #8C4A12;" in css and '--font-heading: "Playfair Display"' in css
    assert "--text-base: 1.0000rem;" in css and "--text-xl: 1.5625rem;" in css  # 1.25 ** 2
    assert "--radius-brand: 6px;" in css and "--spacing: 4px;" in css
    assert "blue" not in css and "oklch" not in css


def test_the_button_on_a_dark_top_can_be_seen():
    def button(**colours):
        p = SPEC.style.palette.model_copy(update=colours)
        css = tokens_to_theme(SPEC.style.model_copy(update={"palette": p}))
        return re.findall(r"--color-button-dark(?:-text)?: (#\w+);", css)
    assert button() == ["#8C4A12", SPEC.style.palette.surface]  # a visible brand colour stays
    assert button(surface="#FFFFFF", ink="#1A1A1A", primary="#2B2B2B") == ["#FFFFFF", "#1A1A1A"]  # dark grey on black: white instead
    assert button(surface="#111111", ink="#FFFFFF", primary="#E0B040") == ["#E0B040", "#111111"]


def test_every_section_kind_has_a_catalog_entry_and_component():
    for kind in get_args(SectionKind):
        assert (TEMPLATE / "src/components" / f"{CATALOG[kind][0]}.astro").exists(), kind


def test_assembler_writes_bakery_site(tmp_path):
    site = assemble(BRIEF, SPEC, tmp_path / "site")
    page = (site / "src/pages/index.astro").read_text(encoding="utf-8")
    order = [page.index(f"<{n}") for n in ("HeroEditorial", "About", "ServicesGrid", "Contact", "Footer")]
    assert order == sorted(order)
    assert '<Footer slot="footer"' in page
    assert r'headline={"Baked \"fresh\" {daily}"}' in page  # quotes and braces stay inside a JS string
    assert '"title": "Nankhatai and khari"' in page and '"icon": "check"' in page
    facts = json.loads((site / "src/site.json").read_text(encoding="utf-8"))
    assert facts["location"] == BRIEF.location and facts["testimonials"] == [] and facts["contact_details"] is None
    assert facts["fonts"] == ["Playfair Display", "Lora"]
    assert "#8C4A12" in (site / "src/styles/theme.css").read_text(encoding="utf-8")
    assert not (site / "node_modules").exists() and (site / "package-lock.json").exists()
    icon = (site / "public/favicon.svg").read_text(encoding="utf-8")
    assert ">K</text>" in icon and 'fill="#8C4A12"' in icon


def test_edits_keep_lf_line_endings(tmp_path):
    site, scope = _site(tmp_path)
    _apply(site, scope, ("src/components/About.astro", "<h2>", "<h2 id='a'>"))
    assert b"\r\n" not in (site / "src/components/About.astro").read_bytes()


def test_index_astro_imports_each_component_once():
    page = index_astro(SPEC)
    assert page.count('import About from "../components/About.astro";') == 1


# --- search/replace applier -------------------------------------------------

def _site(tmp_path):
    (tmp_path / "src/components").mkdir(parents=True)
    (tmp_path / "src/components/About.astro").write_text("<h2>{headline}</h2>\n<p>a</p>\n<p>a</p>\n", encoding="utf-8")
    (tmp_path / "src/site.json").write_text('{"location": "Ahmedabad"}', encoding="utf-8")
    return tmp_path, ScopePlan(allowed_paths=["src/components/About.astro"], protected_paths=PROTECTED)


def _apply(site, scope, *edits):
    return apply_edits(site, scope, [EditBlock(path=p, search=s, replace=r) for p, s, r in edits],
                       check_syntax=lambda *a: None)


def test_exact_match_is_applied_and_previous_text_returned(tmp_path):
    site, scope = _site(tmp_path)
    old = _apply(site, scope, ("src/components/About.astro", "<h2>", '<h2 class="text-primary">'))
    assert '<h2 class="text-primary">' in (site / "src/components/About.astro").read_text(encoding="utf-8")
    assert old["src/components/About.astro"].startswith("<h2>{headline}")


@pytest.mark.parametrize("search,word", [("<h3>", "found 0 times"), ("<p>a</p>", "found 2 times")])
def test_no_match_or_multiple_matches_are_rejected(tmp_path, search, word):
    site, scope = _site(tmp_path)
    before = (site / "src/components/About.astro").read_text(encoding="utf-8")
    with pytest.raises(EditError, match=word):
        _apply(site, scope, ("src/components/About.astro", search, "x"))
    assert (site / "src/components/About.astro").read_text(encoding="utf-8") == before


@pytest.mark.parametrize("path", ["src/site.json", "src/pages/index.astro", "../outside.astro", "C:/x.astro"])
def test_out_of_scope_edit_is_rejected(tmp_path, path):
    site, scope = _site(tmp_path)
    with pytest.raises(EditError):
        _apply(site, scope, (path, "Ahmedabad", "12 Invented Road"))
    assert "Invented" not in (site / "src/site.json").read_text(encoding="utf-8")


def test_protected_path_wins_over_allowed(tmp_path):
    site, _ = _site(tmp_path)
    scope = ScopePlan(allowed_paths=["src/site.json"], protected_paths=PROTECTED)
    with pytest.raises(EditError, match="outside the allowed scope"):
        _apply(site, scope, ("src/site.json", "Ahmedabad", "Mumbai"))


def test_edits_are_all_or_nothing(tmp_path):
    site, scope = _site(tmp_path)
    with pytest.raises(EditError):
        _apply(site, scope, ("src/components/About.astro", "<h2>", "<h3>"),
               ("src/components/About.astro", "missing", "x"))
    assert (site / "src/components/About.astro").read_text(encoding="utf-8").startswith("<h2>")


def test_build_edits_retries_with_the_error(tmp_path):
    site, scope = _site(tmp_path)
    bad = {"edits": [{"path": "src/site.json", "search": "Ahmedabad", "replace": "x"}]}
    good = {"edits": [{"path": "src/components/About.astro", "search": "<h2>", "replace": "<h2 id='a'>"}]}
    replies, prompts = iter([json.dumps(bad), json.dumps(good)]), []
    build_edits(lambda p, **kw: prompts.append(p) or next(replies), "add an id", site, scope,
                check_syntax=lambda *a: None)
    assert "outside the allowed scope" in prompts[1] and "<p>a</p>" in prompts[0]


@pytest.mark.skipif(not (TEMPLATE / "node_modules").exists(), reason="template has no node_modules (npm install)")
def test_astro_parse_check_rejects_broken_markup(tmp_path):
    site = assemble(BRIEF, SPEC, tmp_path / "site")
    shutil.copytree(TEMPLATE / "node_modules", site / "node_modules", symlinks=True)  # ponytail: slow copy; only this test
    scope = ScopePlan(allowed_paths=["src/components/Highlights.astro"], protected_paths=PROTECTED)
    edit = EditBlock(path="src/components/Highlights.astro", search="</h2>", replace="")
    with pytest.raises(EditError, match="does not parse"):
        apply_edits(site, scope, [edit])
    ok = EditBlock(path="src/components/Highlights.astro", search="text-2xl md:text-3xl", replace="text-3xl")
    apply_edits(site, scope, [ok])


# --- supervisor ---------------------------------------------------------------

def test_supervisor_scope_is_limited_to_editable_files(tmp_path):
    site = assemble(BRIEF, SPEC, tmp_path / "site")
    replies, prompts = iter(['{"paths": ["src/site.json"]}', '{"paths": ["src/components/About.astro"]}']), []
    scope = plan_scope(lambda p, **kw: prompts.append(p) or next(replies), "bigger about heading", site)
    assert scope.allowed_paths == ["src/components/About.astro"] and "src/site.json" in scope.protected_paths
    assert "src/components/Gallery.astro" not in prompts[0]  # only sections on this page are offered
    assert "invalid" in prompts[1]


# --- runner -------------------------------------------------------------------

def test_runner_drops_secrets_and_captures_output(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
    r = run([sys.executable, "-c", "import os; print(os.environ.get('OPENAI_API_KEY'), os.environ.get('CI'))"], tmp_path)
    assert r.ok and r.output.strip() == "None 1"
    assert os.environ["OPENAI_API_KEY"] == "sk-secret"


def test_runner_reports_timeout(tmp_path):
    r = run([sys.executable, "-c", "import time; time.sleep(5)"], tmp_path, timeout=0.5)
    assert r.code is None and not r.ok and "timed out" in r.output


# --- graph: approve -> assemble -> build -> site gate ---------------------------

def _graph(tmp_path, builds, customise):
    conn = sqlite3.connect(tmp_path / "cp.sqlite", check_same_thread=False)
    return build_graph(lambda b, f, p: SPEC, tmp_path / "run", SqliteSaver(conn),
                       lambda site: builds.pop(0), customise)


CFG = {"configurable": {"thread_id": "s1"}}
START = {"brief": BRIEF.model_dump(), "revisions": []}


def test_approve_builds_site_then_edit_then_done(tmp_path):
    seen = []

    def customise(request, site_dir):
        seen.append(request)
        return {}, "hero: larger heading"

    g = _graph(tmp_path, [(True, "built"), (True, "rebuilt")], customise)
    g.invoke(START, CFG)
    out = g.invoke(Command(resume={"action": "approve"}), CFG)
    gate = out["__interrupt__"][0].value
    assert gate["gate"] == "site" and gate["build_ok"] and Path(gate["site_dir"], "src/pages/index.astro").exists()
    assert (tmp_path / "run/design.approved.json").exists()
    out = g.invoke(Command(resume={"action": "edit", "request": "bigger hero"}), CFG)
    assert out["__interrupt__"][0].value["site_edits"] == [{"request": "bigger hero", "result": "applied: hero: larger heading"}]
    g.invoke(Command(resume={"action": "done"}), CFG)
    assert g.get_state(CFG).values["status"] == "done" and seen == ["bigger hero"]


def test_a_failed_first_build_is_said_and_can_be_tried_again(tmp_path):
    checked = []

    def refine(site_dir, run_dir, **_):
        checked.append(site_dir)
        ok = GateResult(name="x", passed=True)
        return AuditReport(build=ok, security=ok, seo_a11y=ok, visual_diff=ok), []

    builds = [(False, "npm error network"), (True, "built")]
    g = build_graph(lambda b, f, p: SPEC, tmp_path / "run", SqliteSaver(sqlite3.connect(tmp_path / "cp.sqlite", check_same_thread=False)),
                    lambda site: builds.pop(0), None, refine)
    g.invoke(START, CFG)
    gate = g.invoke(Command(resume={"action": "approve"}), CFG)["__interrupt__"][0].value
    assert not gate["build_ok"] and "network" in gate["build_log"] and not checked  # nothing to check yet
    gate = g.invoke(Command(resume={"action": "check"}), CFG)["__interrupt__"][0].value
    assert gate["build_ok"] and gate["audit_passed"] and len(checked) == 1


def test_a_half_finished_install_is_done_again(tmp_path, monkeypatch):
    ran = []

    def fake(cmd, cwd, **_):
        ran.append(cmd[1])
        return RunResult(cmd, 0, "")
    monkeypatch.setattr(assembler, "run", fake)
    (tmp_path / "node_modules/astro").mkdir(parents=True)  # npm was cut off: folders, but not its list of what is installed
    assembler.build_site(tmp_path)
    (tmp_path / "node_modules/.package-lock.json").write_text("{}")
    assembler.build_site(tmp_path)
    assert ran == ["ci", "run", "run"]


def test_a_finished_site_can_be_opened_again(tmp_path):
    g = _graph(tmp_path, [(True, "built")], lambda request, site_dir: ({}, "done it"))
    g.invoke(START, CFG)
    g.invoke(Command(resume={"action": "approve"}), CFG)
    with pytest.raises(ValueError, match="not finished"):
        reopen(g, CFG)
    g.invoke(Command(resume={"action": "done"}), CFG)
    reopen(g, CFG)
    state = g.get_state(CFG)
    assert state.values["status"] is None and state.tasks[0].interrupts[0].value["gate"] == "site"
    g.invoke(Command(resume={"action": "done"}), CFG)
    assert g.get_state(CFG).values["status"] == "done"


def test_edit_that_breaks_the_build_is_reverted(tmp_path):
    def customise(request, site_dir):
        page = Path(site_dir, "src/pages/index.astro")
        old = page.read_text(encoding="utf-8")
        page.write_text("broken", encoding="utf-8")
        return {"src/pages/index.astro": old}, "broke it"

    g = _graph(tmp_path, [(True, "built"), (False, "error"), (True, "rebuilt")], customise)
    g.invoke(START, CFG)
    g.invoke(Command(resume={"action": "approve"}), CFG)
    out = g.invoke(Command(resume={"action": "edit", "request": "break it"}), CFG)
    gate = out["__interrupt__"][0].value
    assert gate["site_edits"][0]["result"].startswith("reverted") and gate["build_ok"]
    assert "<HeroEditorial" in Path(gate["site_dir"], "src/pages/index.astro").read_text(encoding="utf-8")


def test_undo_gives_back_the_same_bytes_and_never_loses_other_work(tmp_path):
    page = "src/pages/index.astro"

    def customise(request, site_dir):
        old = {page: Path(site_dir, page).read_text(encoding="utf-8")}
        Path(site_dir, page).write_text(old[page] + f"<!-- {request} -->\n", encoding="utf-8", newline="\n")
        return old, request

    audits = []
    g = build_graph(lambda b, f, p: SPEC, tmp_path / "run", SqliteSaver(sqlite3.connect(tmp_path / "cp.sqlite", check_same_thread=False)),
                    lambda site: (True, ""), customise,
                    lambda site, out, **kw: audits.append(kw) or (AuditReport(**{k: GateResult(name=k, passed=True) for k in ("build", "security", "seo_a11y", "visual_diff")}), []))
    act = lambda **d: g.invoke(Command(resume=d), CFG)["__interrupt__"][0].value
    g.invoke(START, CFG)
    gate = act(action="approve")
    site = Path(gate["site_dir"])
    first = (site / page).read_bytes()
    assert not gate["can_undo"] and "no change to take back" in act(action="undo")["site_edits"][-1]["result"]
    act(action="edit", request="one")
    one = (site / page).read_bytes()
    gate = act(action="edit", request="two")
    assert gate["unchecked"] and gate["can_undo"]
    gate = act(action="check")
    assert not gate["unchecked"] and audits == [{}, {"use_critic": False}]  # the critic does not redesign what the owner asked for
    gate = act(action="undo")
    assert (site / page).read_bytes() == one and gate["unchecked"] and gate["site_edits"][-1]["result"] == "undone: two"
    (site / page).write_bytes(one + b"by hand")
    assert "changed in the meantime" in act(action="undo")["site_edits"][-1]["result"] and (site / page).read_bytes() == one + b"by hand"
    (site / page).write_bytes(one)
    assert not act(action="undo")["can_undo"] and (site / page).read_bytes() == first


def test_a_change_or_undo_that_was_cut_off_starts_again_from_the_same_site(tmp_path):
    # real run: the program was closed in the middle of a change, so its edits were in the files and nobody knew
    page, cut = "src/pages/index.astro", []

    def customise(request, site_dir):
        old = {page: Path(site_dir, page).read_text(encoding="utf-8")}
        Path(site_dir, page).write_text(old[page] + f"<!-- {request} -->\n", encoding="utf-8", newline="\n")
        Path(site_dir, "src/extra.txt").write_text(request, encoding="utf-8")
        return old, request

    def build(site):
        Path(site, "dist").mkdir(exist_ok=True)
        Path(site, "dist/index.html").write_bytes(Path(site, page).read_bytes())
        if cut:
            raise KeyboardInterrupt(cut.pop())
        return True, ""

    g = build_graph(lambda b, f, p: SPEC, tmp_path / "run",
                    SqliteSaver(sqlite3.connect(tmp_path / "cp.sqlite", check_same_thread=False)), build, customise)
    act = lambda d: g.invoke(d and Command(resume=d), CFG)["__interrupt__"][0].value
    g.invoke(START, CFG)
    site = Path(act({"action": "approve"})["site_dir"])
    first = (site / page).read_bytes()
    for again in ("one", "two"):
        was = (site / page).read_bytes()
        cut.append("closed")
        with pytest.raises(KeyboardInterrupt):
            act({"action": "edit", "request": again})
        gate = act(None)  # Continue
        assert (site / page).read_bytes() == was + f"<!-- {again} -->\n".encode()
        assert [e["result"] for e in gate["site_edits"]][-1] == f"applied: {again}"
        assert (tmp_path / "run/before" / str(len(gate["site_edits"]) - 1) / "index.html").read_bytes() == was
    cut.append("closed")
    with pytest.raises(KeyboardInterrupt):
        act({"action": "undo"})
    assert act(None)["site_edits"][-1]["result"] == "undone: two"
    assert not act({"action": "undo"})["can_undo"] and (site / page).read_bytes() == first


@pytest.mark.parametrize("cls,word", [("md:text-5xl", "text-5xl"), ("bg-red-500", "red-500"), ("font-sans", "font-sans")])
def test_classes_outside_the_theme_are_rejected(tmp_path, cls, word):
    site, scope = _site(tmp_path)
    with pytest.raises(EditError, match=word):
        _apply(site, scope, ("src/components/About.astro", "<h2>", f'<h2 class="{cls}">'))
    _apply(site, scope, ("src/components/About.astro", "<h2>", '<h2 class="md:text-4xl text-primary text-center">'))


def test_no_op_edit_is_rejected(tmp_path):
    # real run: "make the services heading larger" came back as an edit that changed nothing
    site, scope = _site(tmp_path)
    with pytest.raises(EditError, match="changes nothing"):
        _apply(site, scope, ("src/components/About.astro", "<h2>", "<h2>"))


def test_service_photos_need_a_match_for_every_service():
    from sitetailor.graph.nodes.assembler import service_photos

    spec = SPEC.model_copy(update={"sections": [Section(kind="services-grid", headline="Our work", items=[
        Item(source=t, title=t) for t in ("Hand carving", "CNC cutting", "Mountain temples")])]})
    media = ["x/first-temple.jpg", "x/cnc-cut-panel.jpg", "x/hand-carved-temple.jpg", "x/red-mountain-temple.jpg"]
    assert service_photos(BRIEF.model_copy(update={"media_paths": media}), spec) == [
        "hand-carved-temple.jpg", "cnc-cut-panel.jpg", "red-mountain-temple.jpg"]
    assert service_photos(BRIEF.model_copy(update={"media_paths": media[:3]}), spec) == []


def test_owner_chooses_the_main_button():
    page = index_astro(SPEC, action=("Order online", "https://example.com/shop"))
    assert 'cta={"Order online"} href={"https://example.com/shop"}' in page
    for bad in ({"action_label": "Order"}, {"action_label": "Order", "action_url": "javascript:alert(1)"}):
        with pytest.raises(ValueError):
            BrandBrief(**BRIEF.model_dump() | bad)
