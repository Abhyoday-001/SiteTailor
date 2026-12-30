"""Demo mode: a full run on answers a model gave earlier, for a computer without Ollama or a graphics card.
Only the model is replaced. The approval gate, the build, the audits and the changes are the real ones.

  sitetailor demo                  use the saved answers
  python -m sitetailor.demo        record them again with the real model (after the prompts or schemas changed)
"""
import json
import tempfile
from pathlib import Path

BRIEF = Path("examples/brief_demo.json")
ANSWERS = Path("examples/demo_answers.json")
CHANGES = ["Put the contact details right after the top section.", "Give the About section a dark background.",
           "Keep the menu visible while people scroll down.", 'Change the heading of the services to "Fresh from our oven".',
           'Add a section after the services called "How to order" with three steps: "Tell us the date", "Choose your cake", "Pick it up".']


def is_demo(run_dir) -> bool:
    return run_dir is not None and Path(run_dir).name.startswith("demo_")  # names of other runs never contain "_"


class SavedAnswers:
    """Stands in for OllamaClient."""
    last_prompt_tokens = 0

    def __init__(self, path=ANSWERS):
        self.answers = json.loads(Path(path).read_text(encoding="utf-8"))
        self.used = dict.fromkeys(self.answers, 0)

    def generate(self, model, prompt, **kw) -> str:
        key = next((c for c in self.answers if f"Owner's request: {c}" in prompt), "design" if prompt.startswith("Business brief:") else "looks" if prompt.startswith("Other looks") else None)
        if key is None:
            raise ValueError("the demo has no saved answer for this; it needs a model, see Setup in the README")
        self.used[key] += 1
        return self.answers[key][(self.used[key] - 1) % len(self.answers[key])]

    def unload(self, model) -> None:
        pass

    def loaded(self) -> list:
        return []


def record(config="config/models.yaml") -> None:
    from sitetailor.cli import _vram
    from sitetailor.graph.nodes.assembler import assemble
    from sitetailor.graph.nodes.changes import customise
    from sitetailor.graph.nodes.design_director import propose
    from sitetailor.graph.nodes.looks import other_looks
    from sitetailor.schemas.brand_brief import BrandBrief

    brief, saved = BrandBrief.model_validate_json(BRIEF.read_text(encoding="utf-8")), {}
    with _vram(config).stage("demo", "design") as generate, tempfile.TemporaryDirectory() as tmp:
        def listen(key):
            saved[key] = []
            return lambda prompt, **kw: saved[key].append(generate(prompt, **kw)) or saved[key][-1]

        spec = propose(listen("design"), brief)
        other_looks(listen("looks"), brief, spec)
        print(f"design: {len(saved['design'])} answer(s), {[s.kind for s in spec.sections]}")
        for n, request in enumerate(CHANGES):
            site = assemble(brief, spec, Path(tmp) / str(n))
            print(f"{request}\n  -> {customise(listen(request), request, site)[1]}")
    ANSWERS.write_text(json.dumps(saved, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    record()
