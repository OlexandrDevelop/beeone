# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

import csv
import importlib
from pathlib import Path

import frappe

from beeone_app.tests.base import BeeOneTestCase

# Джерело: docs/бухоблік/податки-і-збори.md › Структура › Предвизначені елементи;
# Поведінка полів › Код бюджетної класифікації.
# код: (найменування, рахунок, КБК)
EXPECTED = {
    "vat": ("Податок на додану вартість", "6412", "14010100"),  # субрахунки 641 (T-2557)
    "income_tax": ("Податок на прибуток", "6413", "11021000"),
    "pit": ("Податок на доходи фізичних осіб", "6411", "11010100"),  # T-2813
    "military_levy": ("Військовий збір", "642", ""),
    "ssc": ("Єдиний соціальний внесок", "651", ""),
    "single_tax": ("Єдиний податок", "6414", "18050400"),
}


def _install():
    try:
        mod = importlib.import_module("beeone_app.ledger.install")
    except ImportError:
        mod = None
    kinds = getattr(mod, "install_subconto_kinds", None)
    accounts = getattr(mod, "install_accounts_class56", None)
    fn = getattr(mod, "install_tax_kinds", None)
    assert callable(fn), "beeone_app.ledger.install.install_tax_kinds is not implemented"
    if callable(kinds):
        kinds()
    if callable(accounts):
        accounts()
    return fn()


class TestBuh023TaxKindData(BeeOneTestCase):
    """Тести BUH-023: 6 предвизначених податків і зборів."""

    def _predefined(self):
        return frappe.get_all(
            "Tax Kind",
            filters={"is_predefined": 1},
            fields=["name", "code", "tax_name", "account", "budget_code", "is_predefined"],
        )

    def _row(self, code):
        _install()
        return frappe.db.get_value(
            "Tax Kind", code, ["name", "code", "tax_name", "account", "budget_code", "is_predefined"], as_dict=True
        )

    def test_six_predefined(self):
        _install()
        rows = self._predefined()
        self.assertEqual(len(rows), 6)
        self.assertEqual({r.code for r in rows}, set(EXPECTED))

    def test_names(self):
        for code, (name, _acc, _kbk) in EXPECTED.items():
            row = self._row(code)
            self.assertIsNotNone(row, code)
            self.assertEqual(row.tax_name, name, code)
            self.assertEqual(int(row.is_predefined), 1, code)

    def test_accounts(self):
        for code, (_name, account, _kbk) in EXPECTED.items():
            self.assertEqual(self._row(code).account, account, code)
        self.assertEqual(self._row("vat").account, "6412")
        self.assertEqual(self._row("military_levy").account, "642")
        self.assertEqual(self._row("ssc").account, "651")
        self.assertEqual(self._row("single_tax").account, "6414")

    def test_budget_codes(self):
        self.assertEqual(self._row("vat").budget_code, "14010100")
        self.assertEqual(self._row("income_tax").budget_code, "11021000")
        self.assertEqual(self._row("single_tax").budget_code, "18050400")
        self.assertEqual(self._row("pit").budget_code, "11010100")
        for code in ("military_levy", "ssc"):
            self.assertFalse(self._row(code).budget_code, code)

    def test_no_separate_legal_entity_single_tax(self):
        _install()
        self.assertFalse(frappe.db.exists("Tax Kind", {"budget_code": "18050300"}))

    def test_name_editable_code_not(self):
        _install()
        doc = frappe.get_doc("Tax Kind", "vat")
        doc.tax_name = "ПДВ"
        doc.budget_code = "14010101"
        doc.save(ignore_permissions=True)
        self.assertEqual(frappe.db.get_value("Tax Kind", "vat", "tax_name"), "ПДВ")
        self.assertEqual(frappe.db.get_value("Tax Kind", "vat", "budget_code"), "14010101")

        doc = frappe.get_doc("Tax Kind", "vat")
        doc.account = "642"
        with self.assertRaises(frappe.ValidationError):
            doc.save(ignore_permissions=True)
        self.assertEqual(frappe.db.get_value("Tax Kind", "vat", "account"), "6412")

    def test_idempotent(self):
        _install()
        before = frappe.db.count("Tax Kind")
        _install()
        self.assertEqual(frappe.db.count("Tax Kind"), before)
        self.assertEqual(len(self._predefined()), 6)

        frappe.db.set_value("Tax Kind", "pit", "tax_name", "ПДФО")
        frappe.db.set_value("Tax Kind", "pit", "budget_code", "11010400")
        _install()
        self.assertEqual(frappe.db.count("Tax Kind"), before)
        self.assertEqual(frappe.db.get_value("Tax Kind", "pit", "tax_name"), "ПДФО")
        self.assertEqual(frappe.db.get_value("Tax Kind", "pit", "budget_code"), "11010400")

    def test_translations_in_ledger_uk_csv(self):
        path = Path(__file__).resolve().parent.parent.parent / "ledger" / "translations" / "uk.csv"
        with open(path, encoding="utf-8", newline="") as f:
            tr = {r[0].strip(): r[1].strip() for r in csv.reader(f) if len(r) >= 2 and r[0].strip()}
        for code, (name, _acc, _kbk) in EXPECTED.items():
            self.assertIn(code, tr, f"no uk translation for {code}")
            self.assertEqual(tr[code], name, code)
