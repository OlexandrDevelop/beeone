# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3116: the defects of the walk through the simple mode (phone 390 px, demo visitor): texts of the home screen, the
label of an income without a payer, the print form of the invoice for a sole proprietor and the wiring of the screens.

A sole proprietor on the single tax keeps no double-entry ledger (the income is taxed on receipt, п. 292.1 ПКУ): the income
is a record of the tax book and the movements of registers; the labels and the print form change nothing there."""

import re
from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.utils import today

from beeone_app.company import fop_home
from beeone_app.company.settings import clear_settings_cache
from beeone_app.money import fop_income
from beeone_app.sales import fop_invoice
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_bank_account, make_cash_box, make_organization
from beeone_app.tests.reports.dataset import make_report_policy

APP = Path(__file__).resolve().parents[2]
INVOICE = "Sales Invoice for Payment"
RNOKPP = "3000000019"


def source(path):
    return (APP / path).read_text(encoding="utf-8")


class TestFopWalkthrough(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.addCleanup(clear_settings_cache)
        self.addCleanup(frappe.set_user, "Administrator")
        self.org = make_organization(legal_entity_kind="individual_entrepreneur").name
        make_report_policy(organization=self.org, tax_system="simplified_3", vat_payer=0, ssc_self_payer=1,
                           single_tax_rate=5, ssc_base_kind="minimum")
        self.account = make_bank_account(owner=self.org).name
        frappe.db.set_value("Organization", self.org, "main_bank_account", self.account)
        frappe.db.set_single_value("BeeOne Settings", "default_organization", self.org)
        frappe.db.set_single_value("BeeOne Settings", "default_vat_rate", fop_invoice._no_vat_rate())
        clear_settings_cache()
        self.day = today()

    # ------------------------------------------------------------------ D8: the home screen, step 1

    def profile_text(self, missing):
        data = {"due": None, "bank": {"connected": True}, "pending": {"count": 0}}
        with patch.object(fop_home, "_declarations", return_value=[]), patch.object(fop_home, "_profile_missing", return_value=missing):
            return next(t for t in fop_home.tasks(self.org, data) if t["key"] == "profile")["text"]

    def test_missing_profile_text_agrees_in_number(self):
        self.assertEqual(self.profile_text(["код ДПС"]), "Не вистачає: код ДПС — без нього декларацію не підписати")
        self.assertEqual(self.profile_text(["РНОКПП", "код ДПС"]), "Не вистачає: РНОКПП, код ДПС — без них декларацію не підписати")

    # ------------------------------------------------------------------ D8: an income without a payer

    def test_income_without_a_payer_is_labelled_neutrally_and_the_data_stay(self):
        """500 ₴ in cash without a payer: the receipt stays on the predefined «Роздрібний покупець», the list says «Без назви клієнта»;
        a named client keeps the name."""
        box = make_cash_box(organization=self.org).name
        retail = frappe.db.get_value("Counterparty", {"predefined_id": "retail_customer"})
        anon = fop_income.add_income(500, self.org, "cash", self.day, cash_box=box)["document"]
        client = frappe.get_doc({"doctype": "Counterparty", "counterparty_name": "ТОВ Іменований", "counterparty_kind": "legal_entity",
                                 "is_customer": 1}).insert(ignore_permissions=True)
        named = fop_income.add_income(250, self.org, "cash", self.day, counterparty=client.name, cash_box=box)["document"]
        self.assertEqual(frappe.db.get_value("Cash Receipt", anon, ["counterparty", "document_amount", "docstatus"]), (retail, 500, 1))
        self.assertEqual(fop_income.income_total(self.org, self.day, self.day), 750)
        feed = {r["document"]: r for r in fop_income.get_feed(self.org, self.day, self.day)["rows"] if r.get("document") in (anon, named)}
        self.assertEqual(feed[anon]["counterparty_name"], "Без назви клієнта")
        self.assertEqual(feed[named]["counterparty_name"], "ТОВ Іменований")
        ops = {r["name"]: r for r in fop_income.operations(self.org, self.day, self.day)["rows"]}
        self.assertEqual((ops[anon]["counterparty_name"], ops[named]["counterparty_name"]), ("Без назви клієнта", "ТОВ Іменований"))
        # the counterparty itself is not renamed
        self.assertEqual(frappe.db.get_value("Counterparty", retail, "counterparty_name"), "Роздрібний покупець")

    # ------------------------------------------------------------------ D8, D9: the print form of the invoice

    def make_invoice(self):
        data = {"new_counterparty": {"name": "ТОВ Замовник", "code": "32855961"}, "rows": [{"service": "Консультація", "qty": 3, "price": 5000}],
                "currency": frappe.db.get_value("Bank Account", self.account, "currency"), "no_vat": 1}
        return frappe.get_doc(INVOICE, fop_invoice.create_invoice(data)["name"])

    def html(self, invoice):
        return frappe.get_print(INVOICE, invoice.name, print_format=fop_invoice.PRINT_FORMAT, doc=invoice)

    def test_print_form_of_a_sole_proprietor_says_rnokpp_and_a_short_number(self):
        frappe.db.set_value("Organization", self.org, {"edrpou": "", "rnokpp": RNOKPP})
        invoice = self.make_invoice()
        number = str(invoice.number or invoice.name)
        html = self.html(invoice)
        self.assertIn(f"РНОКПП: {RNOKPP}", html)
        self.assertNotIn("Код ЄДРПОУ: " + RNOKPP, html)
        short = number.lstrip("0") or "0"
        self.assertIn(f"№ {short} від", html)
        if short != number:
            self.assertNotIn(f"№ {number} від", html)

    def test_print_form_of_a_legal_entity_keeps_edrpou_and_the_full_number(self):
        frappe.db.set_value("Organization", self.org, {"edrpou": "32855961", "rnokpp": ""})
        invoice = self.make_invoice()
        html = self.html(invoice)
        self.assertIn("Код ЄДРПОУ: 32855961", html)
        self.assertIn(f"№ {invoice.number or invoice.name} від", html)

    def test_public_link_fits_the_width_of_a_phone(self):
        """D9: the form has a screen-only rule for ≤ 600 px (tables shrink and wrap, nothing wider than the screen);
        the paper and the PDF are not touched (the rule is `@media screen`)."""
        html = self.html(self.make_invoice())
        rule = re.search(r"@media screen and \(max-width: 600px\)\s*\{(.*?)\n\}", html, re.S)
        self.assertTrue(rule)
        for needle in ("max-width: 100%", "overflow-wrap: anywhere", "table-layout: auto"):
            self.assertIn(needle, rule.group(1))

    # ------------------------------------------------------------------ D1–D4, D6, D7: the wiring of the screens

    def test_tabs_always_show_the_page_and_the_tab_follows_the_screen(self):
        js = source("public/js/beeone_fop_desk.js")
        # D1: a minimized window is restored by the shell, the tab marks the shell's active window
        self.assertIn("W.focus(key)", js)
        self.assertIn("(beeone.shell.windows.wins || {}).active", js)
        self.assertIn("bar.render = function", js)
        css = source("public/css/beeone_fop_desk.css")
        self.assertIn('body.bo-fop-desk.bo-compact .bo-win [data-act="min"] { display: none; }', css)

    def test_menu_items_open_pages_and_search_is_not_in_the_simple_mode(self):
        js = source("public/js/beeone_fop_desk.js")
        for section, page in (("fop-income", "fop-income"), ("fop-invoices", "fop-invoice"), ("fop-taxes", "fop-taxes"),
                              ("fop-reports", "fop-reports"), ("settings", "fop-settings")):
            self.assertIn(f'"{section}": ["{page}"]' if "-" in section else f'{section}: ["{page}"]', js)
        self.assertIn("e.stopImmediatePropagation()", js)
        css = source("public/css/beeone_fop_desk.css")
        self.assertIn("body.bo-fop-desk #small-search-button { display: none !important; }", css)
        self.assertIn(".page-head.fop-head-empty { display: none; }", css)
        core = (APP.parents[1] / "core/frappe/public/scss/beeone/shell/_shell.scss").read_text(encoding="utf-8")
        self.assertIn("body.bo-compact kbd", core)

    def test_add_income_button_opens_the_dialog(self):
        js = source("public/js/beeone_fop_desk.js")
        self.assertIn('go(["fop-income"], { add: 1 })', js)
        page = source("money/page/fop_income/fop_income.js")
        self.assertIn("opts.add", page)
        self.assertIn('frappe.pages["fop-income"].on_page_show', page)

    def test_escape_closes_the_top_dialog(self):
        dialog = (APP.parents[1] / "core/frappe/public/js/frappe/ui/dialog.js").read_text(encoding="utf-8")
        self.assertIn("frappe.ui.escape_top_dialog", dialog)
        self.assertIn("top.hide()", dialog)

    def test_notifications_page_has_the_cards_of_the_mode(self):
        js = source("company/page/fop_notifications/fop_notifications.js")
        self.assertIn("fop-ui fop-set", js)
        self.assertIn("fop-card fop-set-card", js)
        self.assertNotIn("btn btn-sm", js)
