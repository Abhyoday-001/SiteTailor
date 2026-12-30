"""Stage skills: short guidance files from skills/, appended to one stage's system prompt only."""
import re
from pathlib import Path

SKILLS_DIR = Path(__file__).resolve().parents[3] / "skills"
STAGES = {
    "design": ["design-direction", "copywriting"],
    "edit": ["frontend-astro", "minimal-code"],
    "critic": ["critic-rubric"],
}
_CREDIT = re.compile(r"<!--.*?-->\s*", re.DOTALL)  # credit headers stay in the file, not in the prompt


def for_stage(stage: str) -> str:
    """The stage's skill text (credit headers stripped); KeyError for a stage with no skills."""
    return "\n\n".join(_CREDIT.sub("", (SKILLS_DIR / f"{n}.md").read_text(encoding="utf-8")).strip()
                       for n in STAGES[stage])


def system(base: str, stage: str) -> str:
    return base + "\n\n" + for_stage(stage)
