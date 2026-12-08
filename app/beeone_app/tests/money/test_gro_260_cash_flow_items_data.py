# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""GRO-260: predefined Cash Flow Items and cash_flow_item_* constants.

Source: docs/гроші/статті-руху-грошових-коштів.md (Структура › Предвизначені елементи),
tasks/гроші/GRO-260-статті-руху-предвизначені-дані.md.
"""

import importlib
from pathlib import Path

import frappe

from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Cash Flow Item"

# predefined_id: (title, direction, cash_flow_activity) — the table of the spec
EXPECTED = {
    "customer_receipts": ("Оплата від покупців", "receipt", "operating"),
    "supplier_payments": ("Оплата постачальникам", "payment", "operating"),
    "payroll": ("Зарплата", "payment", "operating"),
    "taxes": ("Податки", "payment", "operating"),
    "advance_holder_issue": ("Видача під звіт", "payment", "operating"),
    "advance_holder_return": ("Повернення від підзвітних осіб", "receipt", "operating"),
    "transfer": ("Переміщення між касами", "", "operating"),
    "other_receipts": ("Інше надходження", "receipt", "operating"),
    "other_payments": ("Інша витрата", "payment", "operating"),
    "opening_balance": ("Початковий залишок", "", "operating"),
    "deposit_return": ("Повернення депозиту", "receipt", "investing"),
    "acquiring": ("Надходження від еквайрінгу", "receipt", "operating"),
    "loans": ("Кредити та позики", "", "financing"),
    "currency_exchange": ("Купівля/продаж валюти", "", "operating"),
    # financing items of GRO-358 (T-2343, T-2284)
    "owner_contributions": ("Внески власників", "receipt", "financing"),
    "dividends_paid": ("Виплата дивідендів", "payment", "financing"),
    "loan_flows": ("Отримання / повернення позик", "", "financing"),
    "lease_payments": ("Лізингові платежі", "payment", "financing"),
    "interest_paid": ("Сплата відсотків", "payment", "financing"),
    # the default of the refunds to customers (T-2752)
    "customer_refunds": ("Повернення коштів покупцям", "payment", "operating"),
}


def _run_install_patch():
    try:
        mod = importlib.import_module("beeone_app.money.patches.create_cash_flow_items")
    except ModuleNotFoundError:
        raise AssertionError("patch beeone_app.money.patches.create_cash_flow_items is not implemented") from None
    mod.execute()


def _rows():
    return frappe.get_all(
        DOCTYPE,
        filters={"predefined_id": ["is", "set"]},
        fields=["name", "title", "direction", "cash_flow_activity", "predefined_id", "is_group", "parent_item"],
    )


def _by_id():
    return {r.predefined_id: r for r in _rows()}


class TestGro260CashFlowItemsData(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        _run_install_patch()

    def test_creates_20_predefined(self):
        self.assertEqual(len(_rows()), 20)
        self.assertEqual(set(_by_id()), set(EXPECTED))

    def test_titles_and_directions(self):
        rows = _by_id()
        for pid in (
            "customer_receipts", "supplier_payments", "payroll", "taxes",
            "advance_holder_issue", "advance_holder_return",
            "other_receipts", "other_payments", "acquiring",
            "owner_contributions", "dividends_paid", "lease_payments", "interest_paid", "customer_refunds",
        ):
            title, direction, _activity = EXPECTED[pid]
            self.assertEqual(rows[pid].title, title, pid)
            self.assertEqual(rows[pid].direction, direction, pid)

    def test_service_items_without_direction(self):
        rows = _by_id()
        for pid in ("transfer", "opening_balance", "loans", "currency_exchange", "loan_flows"):
            self.assertEqual(rows[pid].title, EXPECTED[pid][0], pid)
            self.assertFalse(rows[pid].direction, pid)

    def test_activity(self):
        rows = _by_id()
        self.assertEqual(rows["deposit_return"].title, "Повернення депозиту")
        self.assertEqual(rows["deposit_return"].cash_flow_activity, "investing")
        self.assertEqual(rows["deposit_return"].direction, "receipt")
        self.assertEqual(rows["loans"].cash_flow_activity, "financing")
        self.assertEqual(rows["customer_receipts"].cash_flow_activity, "operating")
        for pid, (_t, _d, activity) in EXPECTED.items():
            self.assertEqual(rows[pid].cash_flow_activity, activity, pid)

    def test_install_idempotent(self):
        name = _by_id()["customer_receipts"].name
        frappe.db.set_value(DOCTYPE, name, "title", "Виручка")
        _run_install_patch()
        _run_install_patch()
        self.assertEqual(len(_rows()), 20)
        self.assertEqual(frappe.db.get_value(DOCTYPE, name, "title"), "Виручка")
        self.assertEqual(frappe.db.count(DOCTYPE, {"predefined_id": "customer_receipts"}), 1)

    def test_get_predefined(self):
        try:
            from beeone_app.money.data.cash_flow_items import get_predefined
        except ImportError:
            self.fail("get_predefined is not implemented in beeone_app.money.data.cash_flow_items")

        name = get_predefined("transfer")
        self.assertEqual(frappe.db.get_value(DOCTYPE, name, "title"), "Переміщення між касами")
        self.assertEqual(frappe.db.get_value(DOCTYPE, name, "predefined_id"), "transfer")
        with self.assertRaises(KeyError):
            get_predefined("nope")

    def test_predefined_are_items_not_groups(self):
        rows = _rows()
        self.assertEqual(len(rows), 20)
        for r in rows:
            self.assertEqual(r.is_group, 0, r.predefined_id)
            self.assertFalse(r.parent_item, r.predefined_id)

    def test_extra_items_not_created(self):
        for title in ("Банківські послуги", "Повернення позики"):
            self.assertFalse(frappe.db.exists(DOCTYPE, {"title": title}), title)

    def test_patch_registered(self):
        patches = (Path(__file__).resolve().parents[2] / "patches.txt").read_text(encoding="utf-8")
        self.assertIn("beeone_app.money.patches.create_cash_flow_items", patches)
