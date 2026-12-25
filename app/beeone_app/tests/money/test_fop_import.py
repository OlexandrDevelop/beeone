# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3102: перехід на режим ФОП з іншого сервісу — імпорт доходів і клієнтів таблицею, ручний валютний дохід
(ПКУ п. 292.15, курс НБУ на дату надходження)."""

import frappe
from frappe.utils import today

from beeone_app.company.settings import clear_settings_cache
from beeone_app.money import fop_import, fop_income
from beeone_app.sales import fop_invoice
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import enable_options, make_bank_account, make_cash_box, make_currency, make_currency_rate, make_organization
from beeone_app.tests.factories.money import make_bank_statement_line
from beeone_app.tests.reports.dataset import make_report_policy

CODE = "32855961"
HEAD = "Дата;Сума;Валюта;Від кого;Коментар;Спосіб\n"


class TestFopImport(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.addCleanup(clear_settings_cache)
        self.org = make_organization(legal_entity_kind="individual_entrepreneur").name
        make_report_policy(organization=self.org, tax_system="simplified_3", vat_payer=0, ssc_self_payer=1, single_tax_rate=5, ssc_base_kind="minimum")
        self.account = make_bank_account(owner=self.org).name
        frappe.db.set_value("Organization", self.org, "main_bank_account", self.account)
        frappe.db.set_single_value("BeeOne Settings", "default_organization", self.org)
        frappe.db.set_single_value("BeeOne Settings", "default_vat_rate", fop_invoice._no_vat_rate())
        clear_settings_cache()
        self.day = today()
        self.box = make_cash_box(organization=self.org).name
        frappe.db.set_value("Organization", self.org, "main_cash_box", self.box)

    def income(self):
        return fop_income.income_total(self.org, self.day, self.day)

    def usd(self):
        enable_options("use_multi_currency")
        usd = make_currency("USD").name
        make_currency_rate(currency=usd, rate=41.25, rate_date=self.day)
        return usd, make_bank_account(owner=self.org, currency=usd).name

    # --- AC1: income from a table ----------------------------------------------------------------------------------

    def test_paste_preview_writes_nothing_then_import_adds_and_second_run_skips(self):
        text = HEAD + f"{self.day};1 000,50;;ТОВ Замовник;рахунок №1;на рахунок\n{self.day};500;грн;;продаж;готівка\n{self.day};abc;;;;\n"
        before = frappe.db.count("Bank Receipt"), frappe.db.count("Cash Receipt"), frappe.db.count("Counterparty")
        preview = fop_import.income_preview(text=text, organization=self.org)
        self.assertEqual(preview["summary"], {"ok": 2, "duplicate": 0, "error": 1})
        self.assertEqual([r["amount_uah"] for r in preview["rows"][:2]], [1000.50, 500.0])
        self.assertIn("abc", preview["rows"][2]["message"])
        self.assertEqual([m for m in (frappe.local.message_log or []) if "abc" in str(m)], [])  # no pop-up for a row error
        self.assertEqual((frappe.db.count("Bank Receipt"), frappe.db.count("Cash Receipt"), frappe.db.count("Counterparty")), before)
        self.assertEqual(self.income(), 0)

        result = fop_import.income_import(text=text, organization=self.org)
        self.assertEqual((result["added"], result["skipped"], result["failed"]), (2, 0, 1))
        self.assertEqual(self.income(), 1500.50)  # the book of income = the limit and the base of the taxes
        bank = frappe.get_all("Bank Receipt", filters={"organization": self.org, "docstatus": 1}, fields=["document_amount", "operation_kind", "payment_purpose", "counterparty"])
        self.assertEqual([(b.document_amount, b.operation_kind, b.payment_purpose) for b in bank], [(1000.5, "customer_payment", "рахунок №1")])
        self.assertEqual(frappe.db.get_value("Counterparty", bank[0].counterparty, ["counterparty_name", "is_customer"]), ("ТОВ Замовник", 1))
        cash = frappe.get_all("Cash Receipt", filters={"organization": self.org, "docstatus": 1}, fields=["document_amount"])
        self.assertEqual([c.document_amount for c in cash], [500])

        again = fop_import.income_import(text=text, organization=self.org)
        self.assertEqual((again["added"], again["skipped"], again["failed"]), (0, 2, 1))
        self.assertEqual(self.income(), 1500.50)
        self.assertEqual(frappe.db.count("Counterparty", {"counterparty_name": "ТОВ Замовник"}), 1)

    def test_equal_rows_of_one_file_are_separate_incomes_and_cancel_restores_the_book(self):
        text = HEAD + f"{self.day};300;;Іван;;\n{self.day};300;;Іван;;\n"
        self.assertEqual(fop_import.income_import(text=text, organization=self.org)["added"], 2)
        self.assertEqual(self.income(), 600)
        self.assertEqual(fop_import.income_import(text=text, organization=self.org)["skipped"], 2)
        doc = frappe.get_all("Bank Receipt", filters={"organization": self.org, "docstatus": 1}, pluck="name")[0]
        fop_income.cancel_income("Bank Receipt", doc)  # the book entry is reversed
        self.assertEqual(self.income(), 300)

    def test_headerless_paste_with_tabs_and_xlsx_style_dates(self):
        text = f"{self.day}\t250\tUAH\tПетро\tоплата\tрахунок"
        self.assertEqual(fop_import.income_import(text=text, organization=self.org)["added"], 1)
        self.assertEqual(self.income(), 250)

    def test_file_import_csv(self):
        content = (HEAD + f"{self.day};700;;Олена;;\n").encode("utf-8")
        file = frappe.get_doc({"doctype": "File", "file_name": "doxody.csv", "content": content, "is_private": 1}).insert()
        result = fop_import.income_import(file_url=file.file_url, organization=self.org)
        self.assertEqual(result["added"], 1)
        self.assertEqual(self.income(), 700)

    def test_future_date_and_unknown_currency_are_errors(self):
        text = HEAD + "2999-01-01;100;;;;\n" + f"{self.day};100;XXX;;;\n"
        rows = fop_import.income_preview(text=text, organization=self.org)["rows"]
        self.assertEqual([r["status"] for r in rows], ["error", "error"])

    def test_template_has_the_columns_the_import_reads(self):
        text = fop_import.template("income")
        self.assertEqual(text, HEAD)
        with self.assertRaises(frappe.ValidationError):
            fop_import.income_preview(text=text, organization=self.org)  # a header without rows

    # --- AC2: clients -----------------------------------------------------------------------------------------------

    def test_clients_import_and_find_in_the_invoice_screen(self):
        text = "Назва;ЄДРПОУ/РНОКПП;IBAN;Пошта\nТОВ Альфа;32855961;;alfa@example.com\nФОП Бета;1000000016;;\nТОВ Альфа;32855961;;\n;777;;\nГама;12;;\n"
        preview = fop_import.clients_preview(text=text)
        self.assertEqual(preview["summary"], {"ok": 2, "duplicate": 1, "error": 2})
        self.assertEqual(frappe.db.count("Counterparty", {"edrpou": CODE}), 0)
        result = fop_import.clients_import(text=text)
        self.assertEqual((result["added"], result["skipped"], result["failed"]), (2, 1, 2))
        found = fop_invoice.find_counterparties("Альфа")
        self.assertEqual([(f.counterparty_name, f.edrpou) for f in found], [("ТОВ Альфа", CODE)])
        self.assertEqual(found[0].main_email, "alfa@example.com")
        self.assertEqual(fop_invoice.find_counterparties("1000000016")[0].counterparty_name, "ФОП Бета")
        self.assertEqual(frappe.db.get_value("Counterparty", found[0].name, "is_customer"), 1)
        again = fop_import.clients_import(text=text)
        self.assertEqual((again["added"], again["skipped"]), (0, 3))

    def test_income_import_uses_an_imported_client(self):
        fop_import.clients_import(text=f"Назва;ЄДРПОУ\nТОВ Альфа;{CODE}\n")
        fop_import.income_import(text=HEAD + f"{self.day};900;;{CODE};;\n", organization=self.org)
        cp = frappe.db.get_value("Counterparty", {"edrpou": CODE})
        self.assertEqual(frappe.db.get_value("Bank Receipt", {"organization": self.org, "docstatus": 1}, "counterparty"), cp)
        self.assertEqual(frappe.db.count("Counterparty", {"edrpou": CODE}), 1)

    # --- AC3: a foreign currency by hand ----------------------------------------------------------------------------

    def test_manual_usd_income_equals_the_same_bank_receipt(self):
        usd, account = self.usd()
        result = fop_income.add_income(1000, self.org, "bank", self.day, currency=usd)
        receipt = frappe.get_doc("Bank Receipt", result["document"])
        self.assertEqual((receipt.docstatus, receipt.bank_account, receipt.currency, receipt.document_amount), (1, account, usd, 1000))
        self.assertEqual(self.income(), 41250.00)
        self.assertEqual(result["explain"]["amount_uah"], 41250.00)
        self.assertIn("1\u00a0000,00 USD × курс НБУ 41,2500", result["explain"]["text"])
        self.assertIn("= 41\u00a0250,00 ₴", result["explain"]["text"])
        self.assertIn("292.15", result["explain"]["text"])
        # the same 1000 USD from the bank statement
        line = make_bank_statement_line(bank_account=account, amount=1000, operation_date=self.day, counterparty_code=CODE, counterparty_name="ТОВ Замовник")
        row = next(r for r in fop_income.get_feed(self.org, self.day, self.day)["rows"] if r["name"] == line.name)
        self.assertEqual((row["amount"], row["amount_currency"]), (41250.00, 1000))
        fop_income.answer_line(line.name, "yes")
        self.assertEqual(self.income(), 82500.00)
        # storno: cancelling the manual receipt takes its 41 250 out of the book
        fop_income.cancel_income("Bank Receipt", receipt.name)
        self.assertEqual(self.income(), 41250.00)

    def test_manual_foreign_income_without_account_or_rate_is_refused(self):
        enable_options("use_multi_currency")
        usd = make_currency("USD").name
        with self.assertRaises(frappe.ValidationError):
            fop_income.add_income(10, self.org, "bank", self.day, currency=usd)  # no USD account
        with self.assertRaises(frappe.ValidationError):
            fop_income.add_income(10, self.org, "cash", self.day, currency=usd)  # no USD cash box
        self.assertIsNone(fop_income.conversion(10, usd, self.day)["amount_uah"])

    def test_import_of_usd_rows_takes_the_nbu_rate(self):
        usd, _account = self.usd()
        text = HEAD + f"{self.day};1000;USD;Nordic;invoice 7;\n"
        preview = fop_import.income_preview(text=text, organization=self.org)
        self.assertEqual((preview["rows"][0]["amount_uah"], preview["rows"][0]["status"]), (41250.00, "ok"))
        fop_import.income_import(text=text, organization=self.org)
        self.assertEqual(self.income(), 41250.00)
        self.assertEqual(fop_import.income_import(text=text, organization=self.org)["skipped"], 1)

    def test_page_methods_are_whitelisted_wrappers(self):
        from beeone_app.money.page.fop_income import fop_income as page

        self.assertEqual(page.import_template("clients"), "Назва;ЄДРПОУ/РНОКПП;IBAN;Пошта\n")
        self.assertEqual(page.convert(10, "UAH", self.day)["amount_uah"], 10)

    # --- AC4: no accounting names on the screen ---------------------------------------------------------------------

    def test_screen_has_no_accounting_names_of_receipts(self):
        import os

        folder = frappe.get_app_path("beeone_app", "money", "page", "fop_income")
        text = "".join(open(os.path.join(folder, f), encoding="utf-8").read() for f in ("fop_income.js", "fop_income.css"))
        for word in ("Надходження на рахунок", "Надходження в касу"):
            self.assertNotIn(word, text)
        self.assertIn('"Каса": ["cash", "готівкою"]', text)
