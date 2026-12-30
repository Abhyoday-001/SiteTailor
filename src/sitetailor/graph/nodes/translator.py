"""Translate the approved-to-be English copy into the brief's other languages; code checks every string."""
import json
import re

from sitetailor.graph.nodes.design_director import DesignError
from sitetailor.schemas.brand_brief import BrandBrief
from sitetailor.schemas.design_spec import DesignSpec
from sitetailor.schemas.translation import (
    LANGUAGES,
    english_left,
    page_copy,
    translation_problems,
)

SYSTEM = """You translate the text of a small business's website from English into {name}, written in its own script.
Write what a local shop owner would naturally say to customers: short, everyday words, correct grammar, polite form.
Translate the meaning, not word by word. Add nothing and leave nothing out.
Keep the business name exactly as '{company}'. Keep every number. Write product and dish names the way
{name} speakers write them. Answer only with JSON: the same keys, each with its translation."""


MARK = "{NAME}"  # the model never reads the business name: it writes "Anand Bakery" in the other script however often it is told not to


def tidy(source: str, made: str) -> str:
    """Habits the model repeats when re-asked: the English word again in brackets, a full stop on headlines."""
    if "(" not in source:
        made = re.sub(r"\s*\([^)]*\)", "", made)
    made = made.strip()
    return made if source.rstrip()[-1] in '.!?"' else made.rstrip("।.")


def translate(generate, brief: BrandBrief, spec: DesignSpec, code: str, feedback: str | None = None,
              previous: dict[str, str] | None = None, max_tries: int = 3) -> dict[str, str]:
    """Strings that fail a check are asked again on their own; the good ones are kept.
    The owner's projects and list go in small groups: all of them in one answer would not fit the context."""
    whole = page_copy(brief, spec)
    parts = [[k for k in whole if not k.startswith(("project.", "list."))]]
    for own, size in (("project.", 3), ("list.", 20)):
        keys = [k for k in whole if k.startswith(own)]
        parts += [keys[n:n + size] for n in range(0, len(keys), size)]
    return {k: v for part in parts for k, v in _translate(generate, brief, {k: whole[k] for k in part}, code, feedback, previous, max_tries).items()}


def _translate(generate, brief, source, code, feedback, previous, max_tries) -> dict[str, str]:
    lang = LANGUAGES[code]
    name = brief.company_name
    done = {k: v for k, v in source.items() if v == brief.company_name}  # nothing to translate
    problems, usable = {k: "" for k in source if k not in done}, {}
    for _ in range(max_tries):
        todo = {k: source[k].replace(name, MARK) for k in problems}
        schema = {"type": "object", "properties": {k: {"type": "string"} for k in todo}, "required": list(todo)}
        prompt = f"Business: {brief.business_summary.replace(name, MARK)}\n\nTranslate into {lang.name}:\n" + json.dumps(todo, indent=1, ensure_ascii=False)
        if feedback and previous:
            prompt += ("\n\nCurrent translation:\n" + json.dumps({k: previous.get(k, "").replace(name, MARK) for k in todo}, indent=1, ensure_ascii=False)
                       + f"\n\nThe client asked for this change to it: {feedback.replace(name, MARK)}\nApply exactly that and keep the rest word for word.")
        if any(problems.values()):
            prompt += "\n\nYour previous translations were rejected:\n- " + "\n- ".join(f"{k}: {p.replace(name, MARK)}" for k, p in problems.items())
        try:
            made = json.loads(generate(prompt, system=SYSTEM.format(name=lang.name, company=MARK), schema=schema))
        except json.JSONDecodeError:  # answer cut off
            continue
        done |= {k: tidy(source[k], str(v).replace(MARK, name)) for k, v in made.items() if k in todo}
        problems = translation_problems(source, done, code, brief.company_name)
        for k in [k for k in source if k not in problems]:
            if left := english_left(done[k], name, lang.script):  # worth asking again, not worth stopping for
                usable[k], problems[k] = done[k], f"still in English: {', '.join(left)}. Write these words in {lang.name} too"
        if not problems:
            return done
    if problems.keys() <= usable.keys():
        return done | {k: usable[k] for k in problems}
    raise DesignError(f"{lang.name} translation: " + "; ".join(f"{k}: {p or 'no answer'}" for k, p in problems.items()))
