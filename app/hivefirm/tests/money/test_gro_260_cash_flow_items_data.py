# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""GRO-260: predefined Cash Flow Items and cash_flow_item_* constants.

Source: docs/гроші/статті-руху-грошових-коштів.md (Структура › Предвизначені елементи),
tasks/гроші/GRO-260-статті-руху-предвизначені-дані.md.
"""

import importlib
from pathlib import Path

import frappe

from hivefirm.tests.base import HiveFirmTestCase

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
}


def _run_install_patch():
    try:
        mod = importlib.import_module("hivefirm.money.patches.create_cash_flow_items")
    except ModuleNotFoundError:
        raise AssertionError("patch hivefirm.money.patches.create_cash_flow_items is not implemented") from None
    mod.execute()


def _rows():
    return frappe.get_all(
        DOCTYPE,
        filters={"predefined_id": ["is", "set"]},
        fields=["name", "title", "direction", "cash_flow_activity", "predefined_id", "is_group", "parent_item"],
    )


def _by_id():
    return {r.predefined_id: r for r in _rows()}


class TestGro260CashFlowItemsData(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        _run_install_patch()

    def test_creates_14_predefined(self):
        self.assertEqual(len(_rows()), 14)
        self.assertEqual(set(_by_id()), set(EXPECTED))

    def test_titles_and_directions(self):
        rows = _by_id()
        for pid in (
            "customer_receipts", "supplier_payments", "payroll", "taxes",
            "advance_holder_issue", "advance_holder_return",
            "other_receipts", "other_payments", "acquiring",
        ):
            title, direction, _activity = EXPECTED[pid]
            self.assertEqual(rows[pid].title, title, pid)
            self.assertEqual(rows[pid].direction, direction, pid)

    def test_service_items_without_direction(self):
        rows = _by_id()
        for pid in ("transfer", "opening_balance", "loans", "currency_exchange"):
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
        self.assertEqual(len(_rows()), 14)
        self.assertEqual(frappe.db.get_value(DOCTYPE, name, "title"), "Виручка")
        self.assertEqual(frappe.db.count(DOCTYPE, {"predefined_id": "customer_receipts"}), 1)

    def test_constants_point_to_items(self):
        meta = frappe.get_meta("HiveFirm Settings")
        for field, pid in (
            ("cash_flow_item_customer_receipts", "customer_receipts"),
            ("cash_flow_item_supplier_payments", "supplier_payments"),
        ):
            self.assertTrue(meta.has_field(field), f"HiveFirm Settings has no field {field}")
            value = frappe.db.get_single_value("HiveFirm Settings", field)
            self.assertTrue(value, f"{field} is empty")
            self.assertEqual(frappe.db.get_value(DOCTYPE, value, "predefined_id"), pid)

    def test_get_predefined(self):
        try:
            from hivefirm.money.data.cash_flow_items import get_predefined
        except ImportError:
            self.fail("get_predefined is not implemented in hivefirm.money.data.cash_flow_items")

        name = get_predefined("transfer")
        self.assertEqual(frappe.db.get_value(DOCTYPE, name, "title"), "Переміщення між касами")
        self.assertEqual(frappe.db.get_value(DOCTYPE, name, "predefined_id"), "transfer")
        with self.assertRaises(KeyError):
            get_predefined("nope")

    def test_predefined_are_items_not_groups(self):
        rows = _rows()
        self.assertEqual(len(rows), 14)
        for r in rows:
            self.assertEqual(r.is_group, 0, r.predefined_id)
            self.assertFalse(r.parent_item, r.predefined_id)

    def test_extra_items_not_created(self):
        for title in ("Банківські послуги", "Повернення позики"):
            self.assertFalse(frappe.db.exists(DOCTYPE, {"title": title}), title)

    def test_patch_registered(self):
        patches = (Path(__file__).resolve().parents[2] / "patches.txt").read_text(encoding="utf-8")
        self.assertIn("hivefirm.money.patches.create_cash_flow_items", patches)
