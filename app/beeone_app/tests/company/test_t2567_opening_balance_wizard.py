"""T-2567: «Помічник введення початкових залишків» (docs/компанія/помічник-введення-залишків.md) — the sections by the
options, the check by the rules of the document, one document per section, posting on request, the balance control,
the rows from a CSV / clipboard text."""

import json
from unittest import mock

import frappe

from beeone_app.company.page.opening_balance_wizard import opening_balance_wizard as w
from beeone_app.tests.base import HiveFirmTestCase


class TestOpeningBalanceWizard(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.company import make_cash_box, make_beeone_settings, opening_context
        from beeone_app.tests.factories.products import make_item

        self.addCleanup(clear_settings_cache)
        self.ctx = opening_context()
        make_beeone_settings(use_advance_holders=1, use_payroll=1, use_fixed_assets=1)
        clear_settings_cache()
        self.item = make_item().name
        self.box = make_cash_box(organization=self.ctx["organization"]).name
        self.params = {
            "organization": self.ctx["organization"], "balance_date": "2026-01-31", "warehouse": self.ctx["business_unit"],
            "sections": ["inventory", "cash"], "post_documents": 0,
        }
        self.data = {
            "inventory": [{"item": self.item, "qty": 5, "price": 10}, {}],
            "cash": [{"cash_type": "cash", "cash_box": self.box, "currency": "UAH", "amount": 1000}],
        }

    def test_the_sections_follow_the_options(self):
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.company import make_beeone_settings

        self.assertIn("fixed_assets", [s["key"] for s in w.get_layout()["sections"]])
        make_beeone_settings(use_advance_holders=0, use_payroll=0, use_fixed_assets=0)
        clear_settings_cache()
        keys = [s["key"] for s in w.get_layout()["sections"]]
        self.assertEqual(keys, ["inventory", "cash", "customer_settlements", "supplier_settlements"])
        self.assertEqual(w.get_layout()["defaults"]["balance_date"], "2026-01-31")  # the day before the start

    def test_the_parameters_are_checked(self):
        for broken, message in (
            ({"organization": None}, "Вкажіть організацію"),
            ({"sections": []}, "Виберіть хоч один розділ"),
            ({"warehouse": None}, "Вкажіть склад"),
            ({"balance_date": "2026-02-01"}, "Дата залишків має бути до початку ведення обліку"),
        ):
            with self.assertRaisesRegex(frappe.ValidationError, message):
                w.check(json.dumps({**self.params, **broken}), json.dumps(self.data))

    def test_check_counts_by_the_rules_of_the_document_and_writes_nothing(self):
        before = frappe.db.count("Opening Balance Entry")
        result = w.check(json.dumps(self.params), json.dumps(self.data))
        by = {s["section"]: s for s in result["sections"]}
        self.assertEqual((by["inventory"]["rows"], by["inventory"]["total"], by["inventory"]["error"]), (1, 50.0, None))
        self.assertEqual(by["cash"]["total"], 1000.0)
        self.assertEqual(result["balance"], {"assets": 1050.0, "liabilities": 0.0, "difference": 1050.0})
        self.assertEqual(frappe.db.count("Opening Balance Entry"), before)

    def test_check_shows_the_error_of_the_section(self):
        data = {**self.data, "inventory": [{"item": self.item, "qty": -1, "price": 10}]}
        by = {s["section"]: s for s in w.check(json.dumps(self.params), json.dumps(data))["sections"]}
        self.assertTrue(by["inventory"]["error"])
        self.assertIsNone(by["cash"]["error"])

    def test_create_makes_one_document_per_section(self):
        with mock.patch.object(w.frappe.db, "commit"), mock.patch.object(w.frappe.db, "rollback"):
            result = w.create(json.dumps(self.params), json.dumps(self.data))
        docs = {d["section"]: d for d in result["documents"]}
        self.assertEqual(set(docs), {"inventory", "cash"})
        self.assertTrue(all(d["status"] == "Створено" and d["name"] for d in docs.values()))
        stock = frappe.get_doc("Opening Balance Entry", docs["inventory"]["name"])
        self.assertEqual((stock.operation_kind, stock.business_unit, str(stock.posting_date)), ("inventory", self.ctx["business_unit"], "2026-01-31"))
        self.assertEqual([(r.item, r.qty, r.amount) for r in stock.inventory], [(self.item, 5, 50)])
        self.assertEqual(result["balance"]["difference"], 1050.0)

    def test_an_error_of_one_section_does_not_stop_the_others(self):
        data = {**self.data, "inventory": [{"item": self.item, "qty": -1, "price": 10}]}
        with mock.patch.object(w.frappe.db, "commit"), mock.patch.object(w.frappe.db, "rollback"):
            result = w.create(json.dumps(self.params), json.dumps(data))
        docs = {d["section"]: d for d in result["documents"]}
        self.assertEqual(docs["inventory"]["status"], "Помилка")
        self.assertEqual(docs["cash"]["status"], "Створено")

    def test_the_balance_control(self):
        balance = w._balance({"inventory": 100, "customer_settlements": 30, "supplier_settlements": 50, "payroll_settlements": 20})
        self.assertEqual(balance, {"assets": 130.0, "liabilities": 70.0, "difference": 60.0})
        # an advance of a customer is a liability, an advance paid to a supplier an asset
        balance = w._balance({"customer_settlements": -10, "supplier_settlements": -5})
        self.assertEqual(balance, {"assets": 5.0, "liabilities": 10.0, "difference": -5.0})

    def test_rows_from_a_csv_or_the_clipboard(self):
        self.assertEqual(w.template("inventory"), "item,item_variant,batch,qty,uom,price,amount")
        rows = w.parse_rows("inventory", "﻿item,qty,price\nA,2,5\n,,\n")
        self.assertEqual(rows, [{"item": "A", "qty": "2", "price": "5"}])
        self.assertEqual(w.parse_rows("inventory", "item\tqty\nB\t3\n"), [{"item": "B", "qty": "3"}])
        with self.assertRaisesRegex(frappe.ValidationError, "Не знайдено колонку „qty“"):
            w.parse_rows("inventory", "item,price\nA,5\n")
