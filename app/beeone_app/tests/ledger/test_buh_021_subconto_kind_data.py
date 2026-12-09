# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

import csv
import importlib
from pathlib import Path
import re

import frappe

from beeone_app.tests.base import BeeOneTestCase

# Джерело: docs/бухоблік/види-субконто.md › Структура › Предвизначені елементи.
# код: (найменування, тип значення, динамічний)
EXPECTED = {
    "counterparty": ("Контрагенти", "Counterparty", 0),
    "contract": ("Договори", "Counterparty Contract", 0),
    "settlement_document": ("Документи розрахунків з контрагентами", None, 1),
    "item": ("Номенклатура", "Item", 0),
    "item_category": ("Номенклатурні групи", "Item Category", 0),
    "warehouse": ("Склади", "Business Unit", 0),
    "department": ("Підрозділи", "Business Unit", 0),
    "cash_box": ("Каси", None, 1),
    "bank_account": ("Банківські рахунки", "Bank Account", 0),
    "cash_flow_item": ("Статті руху грошових коштів", "Cash Flow Item", 0),
    "income_expense_item": ("Статті доходів і витрат", "Income Expense Item", 0),
    "employee": ("Працівники", "Employee", 0),
    "earning_kind": ("Види нарахувань і утримань", "Earning Deduction Kind", 0),
    "fixed_asset": ("Необоротні активи", "Fixed Asset", 0),
    "tax_kind": ("Податки і збори", "Tax Kind", 0),
    "batch": ("Партії", None, 1),
}

DOCTYPE_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9 \-_/&().]*$")


def _install():
    try:
        mod = importlib.import_module("beeone_app.ledger.install")
    except ImportError:
        mod = None
    fn = getattr(mod, "install_subconto_kinds", None)
    assert callable(fn), "beeone_app.ledger.install.install_subconto_kinds is not implemented"
    return fn()


def _split(text):
    return [p.strip() for p in (text or "").replace("\n", ",").split(",") if p.strip()]


class TestBuh021SubcontoKindData(BeeOneTestCase):
    """Тести BUH-021: 16 предвизначених видів субконто."""

    def _predefined(self):
        return frappe.get_all(
            "Subconto Kind",
            filters={"is_predefined": 1},
            fields=[
                "name",
                "kind_name",
                "reference_doctype",
                "is_dynamic",
                "allowed_doctypes",
                "is_predefined",
            ],
        )

    def _row(self, code):
        _install()
        return frappe.db.get_value(
            "Subconto Kind",
            code,
            ["name", "kind_name", "reference_doctype", "is_dynamic", "allowed_doctypes", "is_predefined"],
            as_dict=True,
        )

    def test_fifteen_predefined_exist(self):
        _install()
        rows = self._predefined()
        self.assertEqual(len(rows), 16)
        self.assertEqual({r.name for r in rows}, set(EXPECTED))

    def test_names_and_types(self):
        _install()
        for code, (name, ref, dynamic) in EXPECTED.items():
            row = frappe.db.get_value(
                "Subconto Kind", code, ["kind_name", "reference_doctype", "is_dynamic", "is_predefined"], as_dict=True
            )
            self.assertIsNotNone(row, code)
            self.assertTrue(row.kind_name.startswith(name), f"{code}: {row.kind_name!r}")
            self.assertEqual(row.reference_doctype or None, ref, code)
            self.assertEqual(int(row.is_dynamic or 0), dynamic, code)
            self.assertEqual(int(row.is_predefined), 1, code)
        item = self._row("item")
        self.assertEqual(item.kind_name, "Номенклатура")
        self.assertEqual(item.reference_doctype, "Item")
        self.assertEqual(self._row("warehouse").reference_doctype, "Business Unit")
        self.assertEqual(self._row("department").reference_doctype, "Business Unit")

    def test_dynamic_kinds(self):
        for code in ("settlement_document", "cash_box", "batch"):
            row = self._row(code)
            self.assertEqual(int(row.is_dynamic), 1, code)
            self.assertFalse(row.reference_doctype, code)
        for code in set(EXPECTED) - {"settlement_document", "cash_box", "batch"}:
            self.assertFalse(self._row(code).allowed_doctypes, f"{code}: allowed_doctypes only for dynamic kinds")

    def test_cash_box_allowed_doctypes(self):
        self.assertEqual(_split(self._row("cash_box").allowed_doctypes), ["Cash Box", "POS Register"])

    def test_batch_allowed_doctypes(self):
        from beeone_app.ledger.data.subconto_kinds import BATCH_DOCTYPES

        allowed = _split(self._row("batch").allowed_doctypes)
        self.assertEqual(allowed, BATCH_DOCTYPES)
        self.assertIn("Purchase Receipt", allowed)
        self.assertNotIn("Landed Cost", allowed, "landed costs add to the batch of their receipt")

    def _settlement_config(self):
        for modname in ("beeone_app.ledger.data.subconto_kinds", "beeone_app.ledger.data"):
            try:
                mod = importlib.import_module(modname)
            except ImportError:
                continue
            if hasattr(mod, "SETTLEMENT_DOCTYPES"):
                return list(mod.SETTLEMENT_DOCTYPES)
        self.fail("SETTLEMENT_DOCTYPES is not defined in beeone_app.ledger.data")

    def test_settlement_document_allowed_not_empty(self):
        configured = self._settlement_config()
        allowed = _split(self._row("settlement_document").allowed_doctypes)
        self.assertTrue(allowed)
        self.assertEqual(allowed, configured)
        self.assertEqual(len(set(allowed)), len(allowed), "duplicates in allowed_doctypes")
        for dt in allowed:
            self.assertRegex(dt, DOCTYPE_NAME, dt)
        self.assertNotIn("Cash Box", allowed)

    def test_idempotent(self):
        _install()
        before = frappe.db.count("Subconto Kind")
        _install()
        self.assertEqual(frappe.db.count("Subconto Kind"), before)
        self.assertEqual(len(self._predefined()), 16)

        frappe.db.set_value("Subconto Kind", "counterparty", "kind_name", "Клієнти")
        _install()
        self.assertEqual(frappe.db.count("Subconto Kind"), before)
        self.assertEqual(frappe.db.get_value("Subconto Kind", "counterparty", "kind_name"), "Клієнти")
        self.assertEqual(frappe.db.get_value("Subconto Kind", "counterparty", "reference_doctype"), "Counterparty")

    def test_user_can_add_custom_kind(self):
        _install()
        doc = frappe.get_doc(
            {
                "doctype": "Subconto Kind",
                "__newname": "projects",
                "kind_name": "Проєкти",
                "is_dynamic": 0,
                "reference_doctype": "User",
            }
        )
        doc.insert(ignore_permissions=True)
        self.assertEqual(doc.name, "projects")
        self.assertEqual(int(frappe.db.get_value("Subconto Kind", "projects", "is_predefined") or 0), 0)
        _install()
        self.assertEqual(int(frappe.db.get_value("Subconto Kind", "projects", "is_predefined") or 0), 0)
        self.assertEqual(len(self._predefined()), 16)

    def test_translations_in_ledger_uk_csv(self):
        path = Path(__file__).resolve().parent.parent.parent / "ledger" / "translations" / "uk.csv"
        with open(path, encoding="utf-8", newline="") as f:
            rows = [r for r in csv.reader(f) if len(r) >= 2 and r[0].strip()]
        tr = {r[0].strip(): r[1].strip() for r in rows}
        plain = {r[0].strip() for r in rows if len(r) == 2 or not r[2].strip()}
        for code, (name, _ref, _dyn) in EXPECTED.items():
            with self.subTest(code=code):
                self.assertIn(code, tr, f"no uk translation for {code}")
                self.assertTrue(tr[code], f"empty uk translation for {code}")
                if code in plain:
                    # 0ab259d4: a plain identifier row is shared by the whole app («warehouse» → «Склад»,
                    # «employee» → «Співробітник»); the uk name of the kind is its kind_name (test_names_and_types)
                    continue
                self.assertTrue(tr[code].startswith(name), f"{code}: {tr[code]!r}")
