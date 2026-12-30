"""The enquiry form: no server, the visitor's own e-mail or WhatsApp opens with the answers."""
import shutil
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import sync_playwright
from pydantic import ValidationError
from test_changes import _ask
from test_site_builder import BRIEF, SPEC

from sitetailor.graph.nodes.assembler import TEMPLATE, assemble, build_site
from sitetailor.graph.nodes.audit import audit
from sitetailor.graph.nodes.changes import INDEX
from sitetailor.graph.nodes.design_director import _prompt
from sitetailor.schemas.brand_brief import BrandBrief
from sitetailor.schemas.translation import page_copy
from sitetailor.tools.browser import launch, serve

FORM = {"enquiry_email": "orders+web@example.com", "enquiry_whatsapp": "+91 98765-43210", "enquiry_questions": ["For which date?", " "]}


def _brief(**more):
    return BrandBrief(**{**BRIEF.model_dump(), **more})


def test_only_whole_addresses_and_the_model_sees_none_of_it():
    brief = _brief(**FORM)
    assert (brief.enquiry_whatsapp, brief.enquiry_questions) == ("+919876543210", ["For which date?"])
    assert "orders+web" not in _prompt(brief, None, None) and "98765" not in _prompt(brief, None, None)
    assert page_copy(brief, SPEC)["question.1"] == "For which date?"
    for wrong in ({"enquiry_whatsapp": "98765 43210"}, {"enquiry_whatsapp": "+91 98765 43210 / 11"}, {"enquiry_email": "a@b.example?bcc=c@d.example"},
                  {"enquiry_email": "a@b"}, {"enquiry_questions": ["For which date?"]}):
        with pytest.raises(ValidationError):
            _brief(**wrong)


def test_without_an_address_there_is_no_form_and_the_client_can_remove_it(tmp_path):
    assert "Enquiry" not in (assemble(BRIEF, SPEC, tmp_path / "plain") / INDEX).read_text(encoding="utf-8")
    site = assemble(_brief(**FORM), SPEC, tmp_path / "site")
    page = (site / INDEX).read_text(encoding="utf-8")
    assert page.index("<Enquiry ") < page.index("<Contact ")
    _ask(site, "Remove the enquiry form", {"do": "remove section", "section": "enquiry"})
    assert "Enquiry" not in (site / INDEX).read_text(encoding="utf-8")


@pytest.mark.skipif(not (TEMPLATE / "node_modules").exists(), reason="template node_modules missing")
def test_a_visitor_fills_it_in_and_sends(tmp_path):
    brief = _brief(**FORM, languages=["en", "gu"])
    gujarati = "\u0a86 \u0aae\u0abe\u0aa4\u0acd\u0ab0 \u0a9a\u0a95\u0abe\u0ab8\u0ab5\u0abe \u0aae\u0abe\u0a9f\u0ac7 \u0a9b\u0ac7"
    site = assemble(brief, SPEC, tmp_path / "site", translations={"gu": {k: gujarati for k in page_copy(brief, SPEC)}})
    shutil.copytree(TEMPLATE / "node_modules", site / "node_modules", symlinks=True)
    ok, log = build_site(site)
    assert ok, log
    report, _ = audit(site, tmp_path / "shots", gates={"seo": False, "npm_audit": False, "security": False})
    assert report.passed, report.issues()
    with serve(site / "dist") as base, sync_playwright() as p:
        browser = launch(p)
        context = browser.new_context()
        context.route("https://**", lambda r: r.abort())  # nothing leaves this computer
        # the mail link is read, not followed: it would open the mail program of whoever runs the tests
        context.add_init_script("addEventListener('click', (e) => { if (e.target.href?.startsWith('mailto:')) { e.preventDefault(); window.opened = e.target.href; } }, true)")
        page = context.new_page()
        page.goto(base)
        email, whatsapp = page.locator("#enquiry button[value=email]"), page.locator("#enquiry button[value=whatsapp]")
        email.click()  # empty: the browser asks for the name first
        assert page.evaluate("window.opened") is None and page.evaluate("document.activeElement.required")
        page.get_by_label("Your name").fill("Asha & Ravi")
        page.get_by_label("For which date?").fill("12 May?")
        page.get_by_label("Your message").fill("One cake\n50% less sugar, #1 choice")
        topic = page.get_by_label("What is it about?").locator("option").first.inner_text()
        email.click()
        mail = urlsplit(page.evaluate("window.opened"))
        said = parse_qs(mail.query, strict_parsing=True)
        text = f"Your name: Asha & Ravi\nWhat is it about? {topic}\nFor which date? 12 May?\nYour message: One cake\n50% less sugar, #1 choice"
        assert mail.path == "orders+web@example.com" and set(said) == {"subject", "body"} and said["body"][0].replace("\r\n", "\n") == text
        assert page.locator("#enquiry pre").inner_text() == text and page.locator("#enquiry pre").is_visible()
        with context.expect_page() as tab, context.expect_event("request", lambda r: "wa.me" in r.url) as sent:
            whatsapp.click()
        url = urlsplit(sent.value.url)
        assert (url.netloc, url.path, parse_qs(url.query)["text"]) == ("wa.me", "/919876543210", [text]) and tab.value.evaluate("window.opener") is None
        # a long message in Gujarati makes a link Windows would not open: the mail opens without it, and the text is there to copy
        page.goto(base + "/gu/")
        page.locator("#enquiry input").first.fill("Asha")
        page.locator("#enquiry textarea").fill(gujarati * 12)
        page.locator("#enquiry button[value=email]").click()
        assert "body=" not in page.evaluate("window.opened") and gujarati * 12 in page.locator("#enquiry pre").inner_text()
        browser.close()
