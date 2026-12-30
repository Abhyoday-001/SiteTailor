"""Design critic: a different model that sees only screenshots + the rubric (never the builder's code or reasoning)."""
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from sitetailor.llm import skills

SYSTEM = "You are a strict web design critic. Answer only with JSON matching the schema."


class Issue(BaseModel):
    issue: str = Field(description="one concrete visible design problem and where it is; empty if none worth fixing")


class Verdict(BaseModel):
    better: Literal["A", "B", "same"] = Field(description="which version handles the named issue better")
    worse_elsewhere: bool = Field(description="true if the version you chose made anything else look worse")
    reason: str = Field(max_length=300)


def _ask(generate, model, prompt, images):
    raw = generate(prompt, system=skills.system(SYSTEM, "critic"), schema=model.model_json_schema(), images=images)
    try:
        return model.model_validate_json(raw)
    except ValidationError:
        return None


def top_issue(generate, shots: dict[str, str], ignore: list[str] = ()) -> str | None:
    """The single most important design issue on the page, or None."""
    prompt = ("Screenshots of one website: first desktop, then mobile.\n"
              "Name the single most important design problem to fix next.")
    if ignore:
        prompt += "\nDo not name these again (fixes failed):\n- " + "\n- ".join(ignore)
    r = _ask(generate, Issue, prompt, [shots["desktop"], shots["mobile"]])
    return (r.issue.strip() or None) if r else None


def judge(generate, issue: str, champion: dict[str, str], challenger: dict[str, str]) -> bool:
    """Pairwise, asked in both orders (small models favour one position): B wins only if both answers agree."""
    def ask(first, second, b_is):
        prompt = (f"Issue: {issue}\n\nImages 1-2 are version A (desktop, mobile); images 3-4 are version B.\n"
                  "Which version handles this issue better, without making anything else worse?")
        v = _ask(generate, Verdict, prompt, [first["desktop"], first["mobile"], second["desktop"], second["mobile"]])
        return v is not None and v.better == b_is and not v.worse_elsewhere
    return ask(champion, challenger, "B") and ask(challenger, champion, "A")
