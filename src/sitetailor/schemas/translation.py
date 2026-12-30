"""Languages a site can be written in, and the contract for translated copy.

The copy is written and checked in English first, then translated; `translation_problems` checks the result in code.
To add a left-to-right language, add one LANGUAGES entry and have a native reader check its fixed words.
"""
import re
import unicodedata

from pydantic import BaseModel

from sitetailor.schemas.brand_brief import BrandBrief
from sitetailor.schemas.design_spec import DesignSpec


class Language(BaseModel):
    name: str                 # for the prompt
    native: str               # shown in the switcher
    script: str               # Unicode script name, e.g. DEVANAGARI
    fonts: tuple[str, str] | None = None  # heading, body: Google families covering the script (None: the design's own)
    cta: str
    contact: str
    skip: str
    switcher: str             # accessible name of the language switcher
    error_notice: str
    menu_label: str           # accessible name of the menu
    menu: dict[str, str]      # section id -> its menu link
    lists: dict[str, str]     # BrandBrief.catalogue_kind -> what it is called
    more: str                 # button from the short list to the whole one
    search: str
    enquiry: dict[str, str]   # fixed words of the enquiry form (Enquiry.astro)


LANGUAGES: dict[str, Language] = {
    "en": Language(name="English", native="English", script="LATIN", cta="Get in touch", contact="Contact",
                   skip="Skip to content", switcher="Language",
                   error_notice="Technical errors on this site are reported without personal data so they can be fixed.",
                   menu_label="Menu", menu={"about": "About", "highlights": "Why us", "services": "Services",
                                            "testimonials": "Reviews", "gallery": "Photos", "projects": "Projects", "register": "All our work"},
                   lists={"menu": "Menu", "catalogue": "Catalogue", "prices": "Price list"}, more="See all", search="Search",
                   enquiry={"title": "Send an enquiry", "name": "Your name", "topic": "What is it about?", "other": "Something else", "message": "Your message", "email": "Send by e-mail", "whatsapp": "Send on WhatsApp", "note": "Your own app opens with your answers filled in. Nothing is sent until you press send there.", "copy": "Nothing opened, or the message is empty? Copy this text and send it to"}),
    "hi": Language(name="Hindi", native="हिन्दी", script="DEVANAGARI", fonts=("Mukta", "Hind"),
                   cta="संपर्क करें", contact="संपर्क", skip="मुख्य सामग्री पर जाएँ", switcher="भाषा",
                   error_notice="इस साइट की तकनीकी गड़बड़ियों की सूचना निजी जानकारी के बिना भेजी जाती है, ताकि उन्हें ठीक किया जा सके।",
                   menu_label="मेन्यू", menu={"about": "हमारे बारे में", "highlights": "हमारी खासियत", "services": "सेवाएँ",
                                            "testimonials": "ग्राहकों की राय", "gallery": "तस्वीरें", "projects": "हमारे प्रोजेक्ट", "register": "हमारा सारा काम"},
                   lists={"menu": "मेन्यू", "catalogue": "कैटलॉग", "prices": "मूल्य सूची"}, more="सभी देखें", search="खोजें",
                   enquiry={"title": "पूछताछ भेजें", "name": "आपका नाम", "topic": "किस बारे में?", "other": "कुछ और", "message": "आपका संदेश", "email": "ई-मेल से भेजें", "whatsapp": "व्हाट्सऐप पर भेजें", "note": "आपका अपना ऐप खुलेगा, जिसमें आपके जवाब भरे होंगे। जब तक आप वहाँ भेजें नहीं दबाते, कुछ नहीं भेजा जाता।", "copy": "कुछ नहीं खुला, या संदेश खाली है? यह संदेश कॉपी करके यहाँ भेजें:"}),
    "gu": Language(name="Gujarati", native="ગુજરાતી", script="GUJARATI", fonts=("Noto Serif Gujarati", "Hind Vadodara"),
                   cta="સંપર્ક કરો", contact="સંપર્ક", skip="મુખ્ય સામગ્રી પર જાઓ", switcher="ભાષા",
                   error_notice="આ સાઇટની તકનીકી ખામીઓની જાણ અંગત માહિતી વિના કરવામાં આવે છે, જેથી તેને સુધારી શકાય.",
                   menu_label="મેનુ", menu={"about": "અમારા વિશે", "highlights": "અમારી ખાસિયત", "services": "સેવાઓ",
                                           "testimonials": "ગ્રાહકોના અભિપ્રાય", "gallery": "તસવીરો", "projects": "અમારા પ્રોજેક્ટ", "register": "અમારું બધું કામ"},
                   lists={"menu": "મેનુ", "catalogue": "કેટલોગ", "prices": "ભાવ યાદી"}, more="બધું જુઓ", search="શોધો",
                   enquiry={"title": "પૂછપરછ મોકલો", "name": "તમારું નામ", "topic": "શેના વિશે?", "other": "બીજું કંઈક", "message": "તમારો સંદેશ", "email": "ઈ-મેલથી મોકલો", "whatsapp": "વૉટ્સઍપ પર મોકલો", "note": "તમારી પોતાની ઍપ ખુલશે, જેમાં તમારા જવાબો ભરેલા હશે. તમે ત્યાં મોકલો ન દબાવો ત્યાં સુધી કંઈ મોકલાતું નથી.", "copy": "કંઈ ખૂલ્યું નહીં, અથવા સંદેશ ખાલી છે? આ લખાણ કૉપી કરીને અહીં મોકલો:"}),
}


def page_copy(brief: BrandBrief, spec: DesignSpec) -> dict[str, str]:
    """Every string of the site that is translated: the page's copy ("3.headline") and the brief's own texts ("action", "project.1.2": second paragraph,
    "list.1": group, "list.1.2": item, "list.1.2.detail", "question.1": of the enquiry form, "column.1": of the register).
    Owner facts (contact details, location, quotes, prices, project names and places) are not in it."""
    out = {"description": brief.business_summary, "action": brief.action_label or ""}
    out |= {f"project.{n}.{k}": t for n, p in enumerate(brief.projects, 1) for k, t in enumerate(p.paragraphs(), 1)}
    out |= {f"question.{n}": q for n, q in enumerate(brief.enquiry_questions, 1)}
    out |= {f"column.{n}": c for n, c in enumerate(brief.register_of_work.columns if brief.register_of_work else [], 1)}
    for n, g in enumerate(brief.catalogue, 1):
        out[f"list.{n}"] = g.name
        for k, i in enumerate(g.items, 1):
            out[f"list.{n}.{k}"], out[f"list.{n}.{k}.detail"] = i.name, i.detail
    for n, s in enumerate(spec.sections, 1):
        out[f"{n}.headline"] = s.headline
        # testimonials render only the quotes; a body that is just the location is an owner fact
        out[f"{n}.body"] = "" if s.kind == "testimonial" or s.body.strip(" .") == brief.location else s.body
        for k, i in enumerate(s.items, 1):
            out[f"{n}.{k}.title"], out[f"{n}.{k}.detail"] = i.title, i.detail
    return {k: v for k, v in out.items() if v.strip()}


def translated(spec: DesignSpec, text: dict[str, str]) -> DesignSpec:
    """The same design with the page copy replaced by `text` (keys as in page_copy)."""
    return spec.model_copy(update={"sections": [s.model_copy(update={
        "headline": text.get(f"{n}.headline", s.headline), "body": text.get(f"{n}.body", s.body),
        "items": [i.model_copy(update={"title": text.get(f"{n}.{k}.title", i.title),
                                       "detail": text.get(f"{n}.{k}.detail", i.detail)})
                  for k, i in enumerate(s.items, 1)]}) for n, s in enumerate(spec.sections, 1)]})


def script_share(text: str, script: str) -> float:
    """Share of the letters written in this script (1.0 when there are no letters)."""
    letters = [c for c in text if c.isalpha()]
    return sum(unicodedata.name(c, "").startswith(script) for c in letters) / len(letters) if letters else 1.0


def foreign(text: str, source: str, script: str) -> str:
    """Letters and signs of a third script: a Devanagari letter inside a Gujarati word shows as a broken one."""
    return "".join(dict.fromkeys(c for c in text if unicodedata.category(c)[0] in "LM" and c not in source
                                 and not unicodedata.name(c, "").startswith((script, "LATIN", "COMBINING", "ZERO WIDTH", "VARIATION"))))


def english_left(text: str, name: str, script: str) -> list[str]:
    """English words a small model leaves inside a sentence of another script ("sandstone" in Gujarati), or glues to its letters. Capitals (CNC, a product's name) may stay."""
    return [] if script == "LATIN" else list(dict.fromkeys(re.findall(r"(?a:(?<![\w@./:-])[a-z]{3,}(?![\w@./:-]*[@/:]|\.?\w))", text.replace(name, ""))))


def numbers(text: str) -> list[str]:
    """Every number, with native digits read as 0-9, so \u096a\u096b and 45 compare equal."""
    plain = "".join(str(unicodedata.digit(c)) if c.isdigit() else c for c in text)
    return sorted(re.findall(r"\d+", plain))


def translation_problems(source: dict[str, str], made: dict[str, str], code: str, name: str) -> dict[str, str]:
    """key -> what is wrong with its translation. `name`: the company name, which stays as the owner writes it."""
    lang, out = LANGUAGES[code], {}
    for key, a in source.items():
        b = made.get(key, "")
        if not b.strip():
            out[key] = "translation is missing"
        elif numbers(a) != numbers(b):
            out[key] = f"numbers must stay exactly as in the source ({', '.join(numbers(a)) or 'none'})"
        elif name in a and name not in b:
            out[key] = f"keep the business name exactly as '{name}'"
        # short titles may be just a product name, so only running text is judged; the name itself is Latin
        elif len(a.replace(name, "").split()) >= 4 and script_share(b.replace(name, ""), lang.script) < 0.6:
            out[key] = f"write it in {lang.name}, in its own script"
        elif odd := foreign(b, a, lang.script):
            out[key] = f"'{odd}' is not a {lang.name} letter: write every letter in {lang.name}"
        elif len(b) > 3 * len(a) + 40:
            out[key] = "too long: translate only this text, add nothing"
    return out
