# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import csv
import importlib
from pathlib import Path

import frappe

from beeone_app.tests.base import HiveFirmTestCase

# Джерело: docs/бухоблік/план-рахунків.md › Структура › Предвизначені рахунки (класи 5–6).
# код: (найменування, вид, ознаки "КВЗГ", субконто [(код виду, лише обороти)])
CP, CT, SD, TX, EM = "counterparty", "contract", "settlement_document", "tax_kind", "employee"
EXPECTED = {
    "50": ("Довгострокові позики", "passive", "Г", []),
    "501": ("Довгострокові кредити банків у національній валюті", "passive", "", [CP, CT]),
    "502": ("Довгострокові кредити банків в іноземній валюті", "passive", "В", [CP, CT]),
    "55": ("Інші довгострокові зобов'язання", "passive", "", [CP, CT]),
    "60": ("Короткострокові позики", "passive", "Г", []),
    "601": ("Короткострокові кредити банків у національній валюті", "passive", "", [CP, CT]),
    "602": ("Короткострокові кредити банків в іноземній валюті", "passive", "В", [CP, CT]),
    "63": ("Розрахунки з постачальниками та підрядниками", "active_passive", "Г", []),
    "631": ("Розрахунки з вітчизняними постачальниками", "active_passive", "", [CP, CT, SD]),
    "632": ("Розрахунки з іноземними постачальниками", "active_passive", "В", [CP, CT, SD]),
    "64": ("Розрахунки за податками й платежами", "active_passive", "Г", []),
    "641": ("Розрахунки за податками", "active_passive", "Г", [TX]),  # субрахунки 6411… (T-2557)
    "642": ("Розрахунки за обов'язковими платежами", "active_passive", "", [TX]),
    "643": ("Податкові зобов'язання", "active", "Г", [CP, SD]),
    "644": ("Податковий кредит", "passive", "Г", [CP, SD]),
    "65": ("Розрахунки за страхуванням", "passive", "Г", []),
    "651": ("За розрахунками із загальнообов'язкового державного соціального страхування", "passive", "", [TX]),
    "66": ("Розрахунки за виплатами працівникам", "passive", "Г", []),
    "661": ("Розрахунки за заробітною платою", "passive", "", [EM]),
    "663": ("Розрахунки за іншими виплатами", "passive", "", [EM]),
    "68": ("Розрахунки за іншими операціями", "active_passive", "Г", []),
    "681": ("Розрахунки за авансами одержаними", "passive", "В", [CP, CT, SD]),
    "685": ("Розрахунки з іншими кредиторами", "active_passive", "ВГ", [CP, CT]),
    "69": ("Доходи майбутніх періодів", "passive", "", ["income_expense_item"]),
}
PARENTS = {
    "501": "50", "502": "50", "601": "60", "602": "60", "631": "63", "632": "63",
    "641": "64", "642": "64", "643": "64", "644": "64", "651": "65",
    "661": "66", "663": "66", "681": "68", "685": "68",
}  # fmt: skip


def _install_all():
    try:
        mod = importlib.import_module("beeone_app.ledger.install")
    except ImportError:
        mod = None
    kinds = getattr(mod, "install_subconto_kinds", None)
    assert callable(kinds), "beeone_app.ledger.install.install_subconto_kinds is missing"
    kinds()
    fn = getattr(mod, "install_accounts_class56", None)
    assert callable(fn), "beeone_app.ledger.install.install_accounts_class56 is not implemented"
    return fn()


def _acc(code):
    _install_all()
    doc = frappe.get_doc("Ledger Account", code)
    return doc


def _sub(doc):
    return [r.subconto_kind for r in doc.subconto]


class TestBuh033AccountsClass56(HiveFirmTestCase):
    """Тести BUH-033: 24 предвизначені рахунки класів 5–6."""

    def _group(self):
        _install_all()
        return frappe.get_all(
            "Ledger Account",
            filters={"name": ("in", list(EXPECTED)), "is_predefined": 1},
            fields=["name", "account_name", "account_kind", "is_group", "off_balance",
                    "quantity_accounting", "currency_accounting", "parent_account", "description", "is_predefined"],
        )  # fmt: skip

    def test_account_count(self):
        rows = self._group()
        self.assertEqual(len(rows), 24)
        self.assertEqual({r.name for r in rows}, set(EXPECTED))

    def test_groups_flags(self):
        rows = self._group()
        self.assertEqual({r.name for r in rows if int(r.is_group)}, {c for c, v in EXPECTED.items() if "Г" in v[2]})
        self.assertEqual(sum(1 for r in rows if int(r.is_group)), 11)
        self.assertEqual(sum(1 for r in rows if int(r.quantity_accounting)), 0)
        self.assertEqual(sum(1 for r in rows if int(r.currency_accounting)), 5)
        self.assertEqual(sum(1 for r in rows if int(r.off_balance)), 0)

    def test_full_table(self):
        for code, (name, kind, flags, subconto) in EXPECTED.items():
            doc = _acc(code)
            self.assertEqual(doc.account_name, name, code)
            self.assertEqual(doc.account_kind, kind, code)
            self.assertEqual(int(doc.is_group), int("Г" in flags), code)
            self.assertEqual(int(doc.currency_accounting), int("В" in flags), code)
            self.assertEqual(int(doc.quantity_accounting), 0, code)
            self.assertEqual(int(doc.off_balance), 0, code)
            self.assertEqual(_sub(doc), subconto, code)
            self.assertFalse(any(int(r.turnover_only or 0) for r in doc.subconto), code)

    def test_parent_by_prefix(self):
        for code in EXPECTED:
            doc = _acc(code)
            self.assertEqual(doc.parent_account or None, PARENTS.get(code), code)

    def test_502_currency(self):
        doc = _acc("502")
        self.assertEqual(doc.account_kind, "passive")
        self.assertEqual(int(doc.currency_accounting), 1)
        self.assertEqual(_sub(doc), [CP, CT])

    def test_631_three_subconto(self):
        doc = _acc("631")
        self.assertEqual(doc.account_kind, "active_passive")
        self.assertEqual(_sub(doc), [CP, CT, SD])

    def test_641_tax_subconto(self):
        for code in ("641", "642", "651"):
            self.assertEqual(_sub(_acc(code)), [TX], code)
        self.assertEqual(_acc("651").account_kind, "passive")

    def test_643_644(self):
        self.assertEqual(_acc("643").account_kind, "active")
        self.assertEqual(_acc("644").account_kind, "passive")
        for code in ("643", "644"):
            self.assertEqual(_sub(_acc(code)), [CP, SD], code)

    def test_681_currency_passive(self):
        d681, d685 = _acc("681"), _acc("685")
        self.assertEqual(d681.account_kind, "passive")
        self.assertEqual(int(d681.currency_accounting), 1)
        self.assertEqual(d685.account_kind, "active_passive")
        self.assertEqual(int(d685.currency_accounting), 1)

    def test_66_employees(self):
        for code in ("661", "663"):
            doc = _acc(code)
            self.assertEqual(doc.account_kind, "passive", code)
            self.assertEqual(_sub(doc), [EM], code)

    def test_all_predefined_and_described(self):
        rows = self._group()
        self.assertEqual(len(rows), 24)
        for r in rows:
            self.assertEqual(int(r.is_predefined), 1, r.name)
            self.assertTrue((r.description or "").strip(), f"{r.name}: empty description")

    def test_idempotent(self):
        _install_all()
        before = frappe.db.count("Ledger Account")
        _install_all()
        self.assertEqual(frappe.db.count("Ledger Account"), before)
        self.assertEqual(len(self._group()), 24)

        frappe.db.set_value("Ledger Account", "661", "account_name", "Зарплата (змінено)")
        _install_all()
        self.assertEqual(frappe.db.count("Ledger Account"), before)
        self.assertEqual(frappe.db.get_value("Ledger Account", "661", "account_name"), "Зарплата (змінено)")
        self.assertEqual(frappe.db.get_value("Ledger Account", "661", "account_kind"), "passive")

    def test_translations_in_ledger_uk_csv(self):
        path = Path(__file__).resolve().parent.parent.parent / "ledger" / "translations" / "uk.csv"
        with open(path, encoding="utf-8", newline="") as f:
            cells = {c.strip() for r in csv.reader(f) for c in r[:2]}
        for code, (name, *_rest) in EXPECTED.items():
            self.assertIn(name, cells, f"no uk.csv row for account {code}: {name}")
