# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2752: a refund to a customer gets the payment item «Повернення коштів покупцям» by default and saves.

Source: docs/гроші/статті-руху-грошових-коштів.md (Предвизначені елементи, рішення T-2752),
docs/гроші/видаток-з-каси.md (`cash_flow_item`, А4), docs/гроші/списання-з-рахунку.md (`operation_kind`).
"""

import frappe

from beeone_app.tests.base import BeeOneTestCase

DOCTYPE = "Cash Flow Item"
TITLE = "Повернення коштів покупцям"


def _patch():
    from beeone_app.patches import t2752_customer_refunds_item

    t2752_customer_refunds_item.execute()


def _drop_predefined():
    """A site before T-2752: no item `customer_refunds` (rolled back with the test)."""
    frappe.db.delete(DOCTYPE, {"predefined_id": "customer_refunds"})


class TestT2752CustomerRefundItem(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.money.install import create_cash_flow_items

        create_cash_flow_items()

    def test_predefined_payment_item(self):
        from beeone_app.money.data.cash_flow_items import get_predefined

        values = frappe.db.get_value(
            DOCTYPE, get_predefined("customer_refunds"), ["title", "direction", "cash_flow_activity", "is_group"],
            as_dict=True,
        )
        self.assertEqual((values.title, values.direction, values.cash_flow_activity, values.is_group),
                         (TITLE, "payment", "operating", 0))

    def test_cash_payment_refund_default_is_payment_item(self):
        from beeone_app.money.data.cash_flow_items import get_predefined
        from beeone_app.money.doctype.cash_payment.cash_payment_form import default_cash_flow_item

        self.assertEqual(default_cash_flow_item("customer_refund"), get_predefined("customer_refunds"))

    def test_cash_payment_refund_default_ignores_receipt_constant(self):
        from beeone_app.money.data.cash_flow_items import get_predefined
        from beeone_app.money.doctype.cash_payment.cash_payment_form import default_cash_flow_item
        from beeone_app.tests.factories.company import make_beeone_settings

        make_beeone_settings(cash_flow_item_customer_receipts=get_predefined("customer_receipts"))
        item = default_cash_flow_item("customer_refund")
        self.assertNotEqual(frappe.db.get_value(DOCTYPE, item, "direction"), "receipt")

    def test_bank_payment_refund_default_is_payment_item(self):
        from beeone_app.money.data.cash_flow_items import get_predefined
        from beeone_app.money.doctype.bank_payment.bank_payment_form import default_cash_flow_item

        self.assertEqual(default_cash_flow_item("customer_refund"), get_predefined("customer_refunds"))

    def test_refund_with_default_item_saves(self):
        """The finding F-365: the refund with the default item failed on insert («… призначена для надходжень»)."""
        from beeone_app.money.doctype.cash_payment.cash_payment_form import default_cash_flow_item
        from beeone_app.tests.factories.counterparties import make_counterparty
        from beeone_app.tests.factories.money import make_cash_payment

        doc = make_cash_payment(
            operation_kind="customer_refund",
            counterparty=make_counterparty(is_customer=1).name,
            cash_flow_item=default_cash_flow_item("customer_refund"),
        )
        self.assertTrue(frappe.db.exists("Cash Payment", doc.name))

    def test_patch_creates_missing_item(self):
        _drop_predefined()
        _patch()
        _patch()
        rows = frappe.get_all(DOCTYPE, {"predefined_id": "customer_refunds"}, ["title", "direction"])
        self.assertEqual([(r.title, r.direction) for r in rows], [(TITLE, "payment")])

    def test_patch_adopts_user_payment_item_and_keeps_references(self):
        from beeone_app.tests.factories.counterparties import make_counterparty
        from beeone_app.tests.factories.money import make_cash_flow_item, make_cash_payment

        _drop_predefined()
        own = make_cash_flow_item(title=TITLE, direction="payment").name
        doc = make_cash_payment(
            operation_kind="customer_refund", counterparty=make_counterparty(is_customer=1).name, cash_flow_item=own
        )
        _patch()
        _patch()
        self.assertEqual(frappe.db.get_all(DOCTYPE, {"predefined_id": "customer_refunds"}, pluck="name"), [own])
        self.assertEqual(frappe.db.get_value(DOCTYPE, own, ["title", "direction"]), (TITLE, "payment"))
        self.assertEqual(frappe.db.get_value("Cash Payment", doc.name, "cash_flow_item"), own)

    def test_patch_title_conflict_with_receipt_item(self):
        from beeone_app.tests.factories.money import make_cash_flow_item

        _drop_predefined()
        own = make_cash_flow_item(title=TITLE, direction="receipt").name
        _patch()
        _patch()
        names = frappe.db.get_all(DOCTYPE, {"predefined_id": "customer_refunds"}, pluck="name")
        self.assertEqual(len(names), 1)
        self.assertNotEqual(names[0], own)
        self.assertEqual(frappe.db.get_value(DOCTYPE, names[0], ["title", "direction"]),
                         (TITLE + " (виплата)", "payment"))
        self.assertEqual(frappe.db.get_value(DOCTYPE, own, ["title", "direction", "predefined_id"]),
                         (TITLE, "receipt", None))

    def test_patch_registered(self):
        from pathlib import Path

        patches = (Path(__file__).resolve().parents[2] / "patches.txt").read_text(encoding="utf-8")
        self.assertIn("beeone_app.patches.t2752_customer_refunds_item", patches)
