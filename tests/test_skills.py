"""Each stage gets exactly its own skills, and its worst-case prompt fits the 8k context."""
import json
import re
from pathlib import Path

from test_design_workflow import GOOD as GOOD_DICT
from test_site_builder import BRIEF, SPEC

from sitetailor.graph.nodes import code_builder, design_director, supervisor
from sitetailor.graph.nodes.assembler import assemble
from sitetailor.llm import skills
from sitetailor.schemas.brand_brief import BrandBrief
from sitetailor.schemas.design_spec import DesignSpec
from sitetailor.schemas.scope_plan import EditPlan, ScopePlan

BAKERY = BrandBrief.model_validate_json(Path(__file__).parents[1].joinpath("examples/brief_bakery.json").read_text())
NUM_CTX = 8192
GOOD = DesignSpec.model_validate(GOOD_DICT)


def _site(tmp_path):
    assemble(BRIEF, SPEC, tmp_path / "site")
    return tmp_path / "site"


def _tokens(*texts: str) -> int:
    return sum(len(t) for t in texts) // 3  # conservative for English + JSON/markup (~3.5-4 chars per token)


def _heading(name: str) -> str:
    return re.search(r"^# .+$", (skills.SKILLS_DIR / f"{name}.md").read_text(encoding="utf-8"), re.MULTILINE).group(0)


def _skills_in(system: str) -> set[str]:
    return {n for names in skills.STAGES.values() for n in names if _heading(n) in system}


def _recorder(answers):
    calls = []

    def generate(prompt, system=None, schema=None):
        calls.append((prompt, system, schema))
        return answers[min(len(calls), len(answers)) - 1]
    return generate, calls


def test_skill_files_are_short_credited_and_stripped():
    for names in skills.STAGES.values():
        for n in names:
            text = (skills.SKILLS_DIR / f"{n}.md").read_text(encoding="utf-8")
            assert len(text.split()) <= 600, n
            assert text.startswith("<!--") and ("Written for this project" in text or "LICENSES/" in text), n
            for lic in re.findall(r"LICENSES/[\w.-]+", text):
                assert (skills.SKILLS_DIR / lic).is_file(), lic
    for stage in skills.STAGES:
        assert "<!--" not in skills.for_stage(stage)


def test_design_stage_gets_only_design_skills():
    bad = GOOD.model_copy(update={"sections": GOOD.sections[:1]}).model_dump_json()  # fails checks -> a retry
    gen, calls = _recorder([bad, GOOD.model_dump_json()])
    design_director.propose(gen, BAKERY)
    design = [system for _, system, _ in calls if system != design_director.REWRITE]  # rewriting unsupported copy needs no skill
    assert len(design) == 2 and all(_skills_in(system) == {"design-direction", "copywriting"} for system in design)


def test_edit_stage_gets_only_edit_skills_and_supervisor_none(tmp_path):
    site = _site(tmp_path)
    gen, calls = _recorder([json.dumps({"paths": ["src/pages/index.astro"]})])
    supervisor.plan_scope(gen, "Bigger heading", site)
    assert _skills_in(calls[0][1]) == set()

    scope = ScopePlan(allowed_paths=["src/pages/index.astro"], protected_paths=[], impact_checks=[])
    old = (site / "src/pages/index.astro").read_text(encoding="utf-8").splitlines()[1]  # first import line, unique
    edit = json.dumps({"edits": [{"path": "src/pages/index.astro", "search": old, "replace": old + "\n"}]})
    gen, calls = _recorder([edit])
    code_builder.build_edits(gen, "Add a blank line", site, scope, check_syntax=lambda *a: None)
    assert _skills_in(calls[0][1]) == {"frontend-astro", "minimal-code"}


def test_design_retry_prompt_fits_context():
    """Worst case: system + skills + brief + menu + full previous answer + problems + schema + answer."""
    system = skills.system(design_director.SYSTEM, "design")
    prompt = design_director._prompt(BAKERY, None, None)
    retry = "\n\nYour previous answer:\n" + "x" * 6000 + "\n\nIt had these problems.\n" + "- problem " * 60
    schema = json.dumps(DesignSpec.model_json_schema())
    answer = GOOD.model_dump_json(indent=1)
    assert _tokens(system, prompt, retry, schema, answer) < NUM_CTX


def test_edit_prompt_fits_context(tmp_path):
    """Worst case: system + skills + the three largest editable files of a real assembled site + schema + answer."""
    site = _site(tmp_path)
    biggest = sorted(((site / p).read_text(encoding="utf-8") for p in supervisor.editable(site)), key=len)[-3:]
    system = skills.system(code_builder.SYSTEM, "edit")
    schema = json.dumps(EditPlan.model_json_schema())
    answer = "x" * 3000  # six search/replace blocks
    assert _tokens(system, "Change requested by the owner: " + "y" * 300, *biggest, schema, answer) < NUM_CTX
