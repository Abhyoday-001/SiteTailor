"""No invented claims: every word on the page comes from the brief or from a short list of words that claim nothing.

An allowlist, because a list of forbidden claims ("certified", "safe for pets") always misses the next one.
ponytail: checks words, not meaning; brief words in a false combination still pass, the owner's approval covers that."""
import re

from sitetailor.schemas.brand_brief import BrandBrief
from sitetailor.schemas.design_spec import SENTENCE_END, DesignSpec, repair_structure
from sitetailor.schemas.translation import page_copy, translated

# Left out on purpose: absolutes (every, always, never, only, best), praise (fresh, quality, expert), numbers,
# contact channels (call, email, form, online) and anything about method, materials, staff or results.
PLAIN = re.findall(r"\w+", """
a an the this that these those it its they them their there here we us our you your who what which when where how why
and or but so if as than then also too both either other another more some many is are was were be been am do does did
has have had can may will would could should let to of in on at by for from with into about up out over between
through near around along during before after while until ask talk tell say see look find choose pick explore discover
visit come stop start begin get touch contact go plan need want like wish know learn read think help offer provide
give take use bring keep run work question detail information thing something anything part kind type range choice
option selection business company place people person customer client visitor guest everyone someone name service
offering next today now ready welcome hello thank please together back again number
""")
TASK = re.compile(r"(send|see|hide|reveal|remove|get|book|make|find|buy|order|learn|plan|share|track|create|build|manage|rent|hire|call|visit)\b", re.IGNORECASE)  # "Send notes": not a thing
WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?")


def stem(word: str) -> str:
    """Enough to match bake/baking/baked/bakery and rent/rental/rentals; too crude for anything else."""
    w = re.sub(r"['’].*$", "", word.lower())
    for whole in ("customer", "theme"):  # not "custom", a claim, or "them": "a warm theme" is our form's word, not copy
        if w in (whole, whole + "s"):
            return whole
    w = re.sub(r"(?<=\w{4})als?$", "", w)
    return re.sub(r"(?<=\w{3})(?:ings?|e?ries|ery|ies|ied|ed|ers?|es|ly|s|y|e)$", "", w)


PLAIN_STEMS = {stem(w) for w in PLAIN}


def known_words(brief: BrandBrief, *approved: str) -> set[str]:
    """Stems the page may use. `approved`: text a human wrote or already accepted (feedback, the previous copy)."""
    contact = brief.contact_details or ""
    facts = [brief.company_name, brief.business_summary, brief.location, brief.theme, contact, brief.action_label or "", brief.about or "",
             *(f"{s.name} {s.detail}" for s in brief.services), *approved]
    if re.search(r"\d[\d\s-]{6,}\d", contact):
        facts.append("call phone")
    if "@" in contact:
        facts.append("email")
    return PLAIN_STEMS | {stem(w) for f in facts for w in WORD.findall(f)}


def unsupported(text: str, known: set[str]) -> list[str]:
    return list(dict.fromkeys(w for w in WORD.findall(text) if stem(w) not in known))


def _asked(brief: BrandBrief, spec: DesignSpec) -> str:
    """"rice bowls, noodle bowls or build your own": the owner's first services; a capital stays where the brief writes one."""
    small = {stem(w) for w in WORD.findall(" ".join([brief.business_summary, brief.about or "", *(s.detail for s in brief.services)])) if w[0].islower()}
    names = [s.name[0].lower() + s.name[1:] if stem(WORD.findall(s.name)[0]) in small and not s.name[1:2].isupper() else s.name for s in brief.services[:3]]
    if not names:  # quotes from the summary, only when they read as things one can ask about
        quotes = [q for q in _offered(spec, brief) if q.lower() not in _what(brief).lower() and not TASK.match(q)]
        names = [q if q[1:2].isupper() else q[0].lower() + q[1:] for q in quotes[:3]] if len(quotes) > 1 else []
    return " or ".join(filter(None, [", ".join(names[:-1]), names[-1]])) if names else "anything"


def _fallback(brief: BrandBrief, spec: DesignSpec, key: str) -> str:
    """Copy built only from the brief, for a string the model could not write without inventing something."""
    n, *item, field = key.split(".")
    s = spec.sections[int(n) - 1]
    kind = s.kind.split("-")[0]
    if item:  # a card without a sentence is fine; its title is the quote it was built from
        source = s.items[int(item[0]) - 1].source
        return source[:1].upper() + source[1:] if field == "title" else ""
    summary = brief.business_summary.strip().rstrip(".") + "."
    if len(summary.split()) < 8:  # as short as a body may be
        summary += f" Find {brief.company_name} in {brief.location}, and ask us about anything you need."
    short = " ".join(SENTENCE_END.split(summary)[:2])  # a long brief is not a paragraph
    return {("hero", "headline"): brief.company_name, ("hero", "body"): short,
            ("about", "headline"): "About us", ("about", "body"): f"{brief.company_name}, {brief.location}. {short}",
            ("services", "headline"): "What we offer",
            ("contact", "headline"): "Get in touch",
            ("contact", "body"): f"Get in touch with {brief.company_name} to ask about {_asked(brief, spec)}.",
            ("testimonial", "headline"): "What customers say", ("gallery", "headline"): "See our work",
            ("footer", "headline"): brief.company_name}.get((kind, field), "")


def repeats(body: str, other: str, brief: BrandBrief) -> bool:
    """At least three quarters of what `body` says, apart from name and place, is already in `other`."""
    said, name = ({stem(w) for w in WORD.findall(t)} for t in (body, f"{brief.company_name} {brief.location}"))
    said -= PLAIN_STEMS | name
    return bool(said) and len(said & {stem(w) for w in WORD.findall(other)}) >= 0.75 * len(said)


def _offered(spec: DesignSpec, brief: BrandBrief) -> list[str]:
    """The services in the brief's own words, never the model's titles."""
    items = [i for s in spec.sections if s.kind.startswith("services") for i in s.items]
    summary = brief.business_summary
    spelled = {w.lower(): w for w in reversed(WORD.findall(summary))}
    quotes = []
    for i in items if not brief.services else ():
        literal = [m[0] for t in (i.title, i.source if len(i.source.split()) < 4 else "") if t and (m := re.search(re.escape(t), summary, re.IGNORECASE))]
        literal = [q for q in literal if len(q.split()) < 5 and not q.lower().startswith(("made ", "with ", "by ", "for "))]
        words = [spelled.get(w.lower()) for w in WORD.findall(i.title)]
        if len(literal) == 1 and " " not in literal[0] and len(words) > 1 and all(words):  # source "hatha", title "Hatha Yoga"
            literal = [" ".join(words)]
        quotes.append(max(literal, key=len, default=""))
    quotes = quotes or [s.name for s in brief.services]  # the owner's own names, as written
    return [q for n, q in enumerate(quotes) if q and not any(q != o and q in o or q == o and k < n for k, o in enumerate(quotes))]


def _offers(spec: DesignSpec, brief: BrandBrief) -> str:
    """"Check-ups, cleaning and fillings in Koramangala.\""""
    names = _offered(spec, brief)
    last = ", " if any(" and " in q for q in names) else " and "
    line = ", ".join(names[:-1]) + last + names[-1] if len(names) > 1 else "".join(names)
    place = f", {brief.location.lower()}" if brief.location.lower() == "online" else f" in {brief.location}"
    return f"{line[:1].upper()}{line[1:]}{place}." if line and brief.location else ""


def _say_something_new(spec, brief, text, known, rewrite, approved) -> None:
    """Each text says something of its own. A services intro that repeats the page so far is dropped; an about
    text that says the hero again gets one rewrite, then the brief's sentences that the hero leaves out."""
    at = {s.kind.split("-")[0]: f"{n}.body" for n, s in enumerate(spec.sections, 1)}
    hero, about, services = (at.get(k, "") for k in ("hero", "about", "services"))
    head = hero.replace("body", "headline")
    if text.get(head) and text[head] not in approved and repeats(brief.business_summary, text[head], brief):
        text[head] = brief.company_name  # a headline is not the list of services
    for n, s in enumerate(spec.sections, 1):
        k = f"{n}.headline"
        if not s.kind.startswith(("hero", "footer")) and len(text.get(k, "").split()) > 8 and text[k] not in approved:
            text[k] = _fallback(brief, spec, k) or text[k]
    top = f"{text.get(head, '')} {text.get(hero, '')}"
    if text.get(about) and text[about] not in approved and repeats(text[about], top, brief):
        problem = f"It repeats the top of the page: '{top}' Say what else the brief tells about this business."
        new = rewrite({about: (text[about], problem)}).get(about) if rewrite else None
        sentences = SENTENCE_END.split(brief.business_summary.strip())
        rest = " ".join(x for x in sentences if not repeats(x, top, brief))
        if (isinstance(new, str) and len(new.split()) >= 8 and not unsupported(new, known) and not repeats(new, top, brief)
                and set(re.findall(r"\d+", new)) <= set(re.findall(r"\d+", brief.business_summary))):
            text[about] = new.strip()
        elif len(rest.split()) >= 8:
            text[about] = rest
        elif len(sentences[0].split()) >= 8 and len(" ".join(sentences[1:]).split()) >= 8 and text[hero] not in approved:
            text[hero], text[about] = sentences[0], " ".join(sentences[1:])  # the hero had said it all
        elif text[hero] not in approved:  # one fact in the whole brief: the hero says what and where, about says it in full
            text[hero] = _offers(spec, brief) or f"{brief.company_name}, {brief.location}"
            text[about] = brief.business_summary
    if text.get(services) and text[services] not in approved and repeats(text[services], f"{top} {text.get(about, '')}", brief):
        text[services] = ""


def _what(brief: BrandBrief) -> str:
    """What the business is, "Family dental clinic": the summary up to the word that starts its details."""
    clause = re.split(r"[:;.]", brief.business_summary)[0].strip()
    cuts = [clause, *(clause[:m.start()] for m in re.finditer(r" (?:with|for|offering|making|selling|serving|delivering|providing|working|by)\b", clause))]
    whole = [c for c in cuts if 2 <= len(c.split()) <= 7 and ("," not in c or " and " in c.rsplit(",", 1)[1])]
    return max((c for c in whole if not re.search(r" (making|offering|selling|serving|working|delivering|providing)\b", c)), key=len, default="")


def _what_and_where(brief: BrandBrief) -> str:
    what, place = _what(brief), brief.location.split(",")[0].strip()
    if not what:
        return ""
    here = f"{what} in {place}"
    nowhere = " in " in what or place.lower() == "online" or re.search(r"\b(app|software|platform|online)\b", brief.business_summary, re.IGNORECASE)
    return what if nowhere or len(here.split()) > 9 else here


def finish(spec: DesignSpec, brief: BrandBrief) -> DesignSpec:
    """First proposal only. The hero says what the business offers: its headline is not just the name, and its text is the
    owner's summary when the model's repeats the About text or names nothing on offer. Contact does not repeat About either."""
    name = PLAIN_STEMS | {stem(w) for w in WORD.findall(f"{brief.company_name} {brief.location}")}
    offered = _stems(" ".join([brief.business_summary, *(s.name for s in brief.services)])) - name
    def again(text):
        return bool(brief.about) and any(repeats(x, brief.about, brief) for x in SENTENCE_END.split(text))
    rest = brief.business_summary[len(_what(brief)):].lstrip(" ,:;.") if _what(brief) else ""
    story = _stems(" ".join([brief.about or "", *(s.detail for s in brief.services)])) - offered - name - _stems(brief.theme)
    told = known_words(brief.model_copy(update={"about": None}))
    def calls_nobody(text):  # "a phone call" in the owner's story is not a number to call
        return not re.search(r"\d{4}", brief.contact_details or "") and re.search(r"\b(call|phone)\b", text, re.IGNORECASE)
    out = []
    for n, s in enumerate(spec.sections, 1):
        if s.kind.startswith("hero"):
            said = _stems(s.headline) - name
            if not said or 2 * len(said & story) >= len(said):  # only the name, or a detail: "Find cement on the site"
                s = s.model_copy(update={"headline": _what_and_where(brief) or s.headline})
            if again(s.body) or calls_nobody(s.body) or not _stems(s.body) & offered:
                s = s.model_copy(update={"body": _fallback(brief, spec, f"{n}.body")})
            if rest and _stems(_what(brief)) <= _stems(s.headline) and repeats(s.body, brief.business_summary, brief):
                s = s.model_copy(update={"body": rest[:1].upper() + rest[1:]})  # the headline has said what it is
            hero = f"{s.headline} {s.body}".lower()
        elif s.kind == "about" and brief.about and unsupported(s.headline, told):  # "Three of us bake at the counter": the story, bent
            s = s.model_copy(update={"headline": "About us"})
        elif s.kind == "contact" and (again(s.body) or calls_nobody(s.body) or unsupported(s.body, told) or "about anything" in s.body):
            s = s.model_copy(update={"body": _fallback(brief, spec, f"{n}.body")})
        elif s.kind == "highlights" and sum(i.title.lower() not in hero for i in s.items) < 2 and len(spec.sections) > 4:
            continue  # the hero has just said these words
        out.append(s)
    return drop_repeated_about(spec.model_copy(update={"sections": out}), brief)


def drop_repeated_about(spec: DesignSpec, brief: BrandBrief) -> DesignSpec:
    """An about text that only says the hero and the cards again is left out, unless the owner wrote it."""
    rest = " ".join(f"{s.headline} {s.body} {' '.join(f'{i.title} {i.detail}' for i in s.items)}" for s in spec.sections
                    if s.kind.startswith(("hero", "services")))
    kept = [s for s in spec.sections if s.kind != "about" or brief.about or not repeats(s.body, rest, brief)]
    return spec.model_copy(update={"sections": kept}) if len(kept) >= 4 else spec


def _stems(text: str) -> set[str]:
    return {stem(w) for w in WORD.findall(text) if len(w) > 2} - PLAIN_STEMS


def tidy(spec: DesignSpec, brief: BrandBrief, approved: tuple[str, ...] = ()) -> DesignSpec:
    """Supported words can still make a poor text. The patterns that code can recognise get the fallback:
    a card whose title is not in the summary ("Information"), two cards for one offering, and a headline that repeats a
    word ("Caring care"), is all mood ("Fun techy bright"), bends a name before a number ("Sectors 29") or lists everything."""
    text = {k: v for k, v in page_copy(brief, spec).items() if k[0].isdigit()}
    facts = f"{brief.company_name} {brief.business_summary} {brief.location} {brief.contact_details or ''}"
    offered, said = {stem(w) for w in WORD.findall(brief.business_summary)}, _stems(facts)
    place = {stem(w) for w in WORD.findall(f"{brief.company_name} {brief.location}")}
    written = {w.lower() for w in WORD.findall(facts)}
    drop: dict[int, set[int]] = {}
    for n, s in enumerate(spec.sections, 1):
        k = f"{n}.headline"
        line = text.get(k, "")
        words = [stem(w) for w in WORD.findall(line) if stem(w) not in PLAIN_STEMS]
        # inside the page a name, an address or a greeting is no heading
        empty = not s.kind.startswith(("hero", "contact")) and (line.lower().startswith("welcome to") or bool(words) and set(words) <= place)
        if line and line not in approved and s.kind != "footer" and (empty or line != brief.company_name) and (
                empty or len(words) > len(set(words)) or (words and not set(words) & said)
                or any(w.lower() not in written for w in re.findall(r"([^\W\d_]+) \d", line))
                or (s.kind.startswith("hero") and len(line.split()) > 9)):
            text[k] = _fallback(brief, spec, k) or line
        if s.kind == "contact" and "\n" in text.get(f"{n}.body", ""):  # a pasted address block, printed beside it anyway
            text[f"{n}.body"] = _fallback(brief, spec, f"{n}.body")
        if not s.kind.startswith("services") or brief.services:
            continue
        kept: list[set[str]] = []
        titles = [_stems(i.title) for i in s.items]
        for i in range(1, len(s.items) + 1):
            k = f"{n}.{i}.title"
            if text[k] not in approved and any(stem(w) not in offered for w in WORD.findall(text[k]) if len(w) > 3):
                text[k] = _fallback(brief, spec, k)
            mine = _stems(text[k])
            sums_up = sum(bool(o) and o < mine for o in titles) > 1  # "Handloom saree and stole" beside Sarees and Stoles
            if (sums_up or any(mine == o or 3 * len(mine & o) >= 2 * min(len(mine), len(o)) >= 4 for o in kept)) and len(s.items) - len(drop.get(n, ())) > 2:
                drop.setdefault(n, set()).add(i)
            else:
                kept.append(mine)
    spec = translated(spec, text)
    sections = [s.model_copy(update={"items": [x for i, x in enumerate(s.items, 1) if i not in drop.get(n, ())]}) for n, s in enumerate(spec.sections, 1)]
    return repair_structure(spec.model_copy(update={"sections": sections}))  # a grid that lost cards becomes a list


def ground(spec: DesignSpec, brief: BrandBrief, rewrite=None, approved: tuple[str, ...] = (), tries: int = 2) -> DesignSpec:
    """Replace unsupported copy: ask `rewrite({key: (text, bad words)}) -> {key: text}` first, then keep only the
    sentences that pass, then use the fallback. What comes out always passes."""
    approved = (*approved, brief.about) if brief.about else approved  # the owner's own words, however short
    known = known_words(brief, *approved)
    owner = {s.detail for s in brief.services}  # shown as written, however short
    text = {k: v for k, v in page_copy(brief, spec).items() if k[0].isdigit()}  # those are the brief itself
    for _ in range(tries if rewrite else 0):
        bad = {k: (v, w) for k, v in text.items() if (w := unsupported(v, known))}
        if not bad:
            break
        # digits are checked by design_problems, which has already run: a rewrite may not bring any
        text |= {k: v.strip() for k, v in rewrite(bad).items() if k in bad and isinstance(v, str) and v.strip()
                 and set(re.findall(r"\d+", v)) <= set(re.findall(r"\d+", bad[k][0]))}
    for k, v in text.items():
        if unsupported(v, known):
            kept = " ".join(x for x in SENTENCE_END.split(v) if not unsupported(x, known))
            enough = 8 if k.count(".") == 1 and k.endswith("body") else 4
            text[k] = kept if len(kept.split()) >= enough and not k.endswith(("headline", "title")) else _fallback(brief, spec, k)
    for n, s in enumerate(spec.sections, 1):
        body = f"{n}.body"
        if body in text and s.kind.startswith(("hero", "about", "contact")) and text[body] != brief.about and len(text[body].split()) < 8:
            text[body] = _fallback(brief, spec, body)
        facts = [x.strip() for x in (brief.contact_details or "").splitlines() if x.strip()]
        address = PLAIN_STEMS | {stem(w) for t in (brief.company_name, brief.location) for w in WORD.findall(t)}
        if s.kind == "contact" and (any(f in text.get(body, "") for f in facts) or not unsupported(text.get(body, ""), address)):  # printed beside it, from the brief
            text[body] = _fallback(brief, spec, body)
        # a card's sentence must add a fact: not a stub ("Sourdough baked."), nor the names of the cards again
        cards = [text.get(f"{n}.{k}.title", "") for k in range(1, len(s.items) + 1)]
        said = PLAIN_STEMS | {stem(w) for t in (brief.company_name, brief.location, "sell sells make makes serve serves", *cards) for w in WORD.findall(t)}
        for k in range(1, len(s.items) + 1) if s.kind != "numbers" else ():
            detail = text.get(f"{n}.{k}.detail", "")
            others = sum(bool(c) and _stems(c) <= _stems(detail) for j, c in enumerate(cards, 1) if j != k)  # tells the whole list again
            if detail and detail not in owner and (len(detail.split()) < 4 or others > 1 or not unsupported(detail, said)):
                text[f"{n}.{k}.detail"] = ""
    _say_something_new(spec, brief, text, known, rewrite, approved)
    return tidy(translated(spec, text), brief, approved)
