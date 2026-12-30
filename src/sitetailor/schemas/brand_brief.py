"""Company brief, assets and optional old-site URL."""
import csv
import io
import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class Service(BaseModel):
    """One offering in the owner's own words; shown on its card exactly as written."""
    name: str = Field(min_length=2)
    detail: str = Field("", description="one sentence: what it is or who it is for")


class Project(BaseModel):
    """One finished piece of work: a card on the home page and, with a text or a photo, a page of its own. Shown as written."""
    name: str = Field(min_length=2, max_length=80)
    place: str = Field("", max_length=80, description="where and when, e.g. 'Siddhpur, 2019'")
    detail: str = Field("", max_length=1000, description="what was done, in the owner's words; an empty line starts a new paragraph")
    photos: list[str] = Field([], max_length=12, description="paths; the first is the large one")

    def paragraphs(self) -> list[str]:
        return [t.strip() for t in re.split(r"\n\s*\n", self.detail) if t.strip()]


class ListItem(BaseModel):
    """One thing on the menu, in the catalogue or on the price list. The price is shown exactly as written."""
    name: str = Field(min_length=2, max_length=80)
    price: str = Field("", max_length=40, description="as the owner writes it: '₹450', 'from ₹1,200 a kg', 'on request'")
    detail: str = Field("", max_length=200)
    photo: str | None = None


class ListGroup(BaseModel):
    name: str = Field("", max_length=80, description="e.g. 'Cakes'; may be empty when there is only one group")
    items: list[ListItem] = Field(min_length=1, max_length=60)


def list_items(text: str) -> list[dict]:
    """One item a line, "name | price | a line of text"; a row pasted from a spreadsheet has tabs instead of bars."""
    rows = [[x.strip() for x in re.split(r"[|\t]", line, maxsplit=2)] for line in text.splitlines() if line.strip(" |\t")]
    return [dict(zip(("name", "price", "detail"), row, strict=False)) for row in rows]


class Register(BaseModel):
    """A long table of the owner's, such as every job since 1985. Cells are shown as written; only the headings are translated."""
    columns: list[str] = Field(min_length=1, max_length=8)
    rows: list[list[str]] = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def whole_table(self):
        for n, c in enumerate(self.columns, 1):
            if not c.strip():
                raise ValueError(f"column {n} has no heading")
        for n, r in enumerate(self.rows, 1):
            if len(r) != len(self.columns):
                raise ValueError(f"row {n} has {len(r)} cells, the headings are {len(self.columns)}")
            if any(len(x) > 300 for x in r):
                raise ValueError(f"row {n} has a cell with more than 300 characters")
        return self


def register_table(text: str) -> Register | None:
    """Rows pasted from a spreadsheet (tabs) or the text of a CSV file. A title above the headings and empty rows and columns are left out;
    over two columns it is not dropped, because it could be a heading row with one missing."""
    if not text.strip():
        return None
    mark = max("\t;,", key=lambda c: (c == "\t" and "\t" in text, text.count(c)))
    try:
        rows = [[" ".join(x.split()) for x in row] for row in csv.reader(io.StringIO(text.strip("\r\n"), newline=""), delimiter=mark)]
    except csv.Error as e:
        raise ValueError(f"the list could not be read ({e})") from e
    rows = [r for r in rows if any(r)]
    width = max(map(len, rows))
    rows = [r + [""] * (width - len(r)) for r in rows]
    used = [k for k in range(width) if any(r[k] for r in rows)]
    rows = [[r[k] for k in used] for r in rows]
    while len(used) > 2 and len(rows) > 1 and sum(map(bool, rows[0])) == 1:
        rows.pop(0)
    if len(rows) < 2:
        raise ValueError("the list needs a line with headings and at least one row under it")
    return Register(columns=rows[0], rows=rows[1:])


class BrandBrief(BaseModel):
    company_name: str
    business_summary: str
    location: str
    theme: str = Field(description="Mood/theme, e.g. 'warm, heritage'")
    logo_path: str | None = None
    media_paths: list[str] = []
    old_site_url: str | None = None
    contact_details: str | None = Field(None, description="address, phone, hours exactly as the owner gave them")
    services: list[Service] = Field([], max_length=6, description="the owner's services, 2 to 6; none = taken from the summary")
    projects: list[Project] = Field([], max_length=12, description="finished work to show, the best first; the model never sees or rewrites it")
    register_of_work: Register | None = Field(None, description="every job in a searchable table, up to 1000 rows; the model never sees it")
    catalogue: list[ListGroup] = Field([], max_length=12, description="menu, catalogue or price list, up to 150 items; the model never sees or rewrites it")
    catalogue_kind: Literal["menu", "catalogue", "prices"] = Field("menu", description="what the list is called on the site")
    about: str | None = Field(None, description="two or three sentences by the owner about the business; the About section shows them as written")
    bold_colour: bool = Field(False, description="true only when the owner asks for large areas in the brand colour; "
                              "default: neutral backgrounds, brand colour for buttons, icons and small details")
    testimonials: list[str] = Field([], description="real customer quotes with names, as supplied")
    languages: list[str] = Field(["en"], description="website languages as codes (schemas/translation.py); the first is the "
                                 "main page, the others get their own page and a switcher")
    action_label: str | None = Field(None, description="words on the main button, e.g. 'Order online'; default 'Call us' when contact_details has a phone number, else 'Get in touch'")
    action_url: str | None = Field(None, pattern=r"^(https://|mailto:|tel:)\S+$", description="where the main button leads; default: the contact section")
    enquiry_email: str | None = Field(None, description="an enquiry form on the site opens the visitor's e-mail with a message to this address")
    enquiry_whatsapp: str | None = Field(None, description="the same on WhatsApp: a number with its country code, e.g. '+91 98765 43210'")
    enquiry_questions: list[str] = Field([], max_length=5, description="the owner's own questions in that form, e.g. 'For how many guests?'; name, service and message are always asked")
    error_dsn: str | None = Field(None, description="optional Sentry-compatible DSN (e.g. self-hosted GlitchTip) for the "
                                  "generated site's error reports; no DSN = no tracking code in the site")

    @model_validator(mode="after")
    def whole_action(self):
        if bool(self.action_label) != bool(self.action_url):
            raise ValueError("action_label and action_url belong together: give both or neither")
        # a phone number has 10 to 13 digits on one line; opening hours and postcodes have fewer
        phone = re.search(r"(?<![\w:])\+?\(?\d[\d ()-]{8,}\d(?![\w:])", self.contact_details or "")
        if not self.action_url and phone and 10 <= len(re.sub(r"\D", "", phone[0])) <= 13:
            self.action_label, self.action_url = "Call us", "tel:" + re.sub(r"[^\d+]", "", phone[0])
        return self

    @field_validator("enquiry_email")
    @classmethod
    def whole_address(cls, v):
        if v and not re.fullmatch(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", v, re.ASCII):
            raise ValueError("write one e-mail address, e.g. hello@example.com")
        return v or None

    @field_validator("enquiry_whatsapp")
    @classmethod
    def whole_number(cls, v):
        """wa.me needs the country code; guessing it could send a visitor's message to a stranger."""
        digits = re.sub(r"[\s().-]", "", v or "")
        if v and not re.fullmatch(r"\+[1-9]\d{9,14}", digits):
            raise ValueError("write the WhatsApp number with + and the country code, e.g. +91 98765 43210")
        return digits or None

    @field_validator("enquiry_questions")
    @classmethod
    def short_questions(cls, v):
        v = [q.strip() for q in v if q.strip()]
        if any(len(q) > 80 for q in v):
            raise ValueError("a question has at most 80 characters")
        return v

    @model_validator(mode="after")
    def questions_need_a_form(self):
        if self.enquiry_questions and not (self.enquiry_email or self.enquiry_whatsapp):
            raise ValueError("give an e-mail address or a WhatsApp number for the enquiry form")
        return self

    @field_validator("services")
    @classmethod
    def enough_for_a_section(cls, v):
        if len(v) == 1:
            raise ValueError("services: give at least two, or none")
        return v

    @field_validator("catalogue")
    @classmethod
    def list_fits(cls, v):
        if sum(len(g.items) for g in v) > 150:
            raise ValueError("at most 150 items in all")
        if len(v) > 1 and any(not g.name.strip() for g in v):
            raise ValueError("give each group a name")
        return v

    @field_validator("languages")
    @classmethod
    def known_languages(cls, v):
        from sitetailor.schemas.translation import (
            LANGUAGES,  # it imports this module
        )

        v = list(dict.fromkeys(v))
        if not v or (bad := [c for c in v if c not in LANGUAGES]):
            raise ValueError(f"languages must be one or more of {', '.join(LANGUAGES)}" + (f"; not supported yet: {', '.join(bad)}" if v else ""))
        return v
