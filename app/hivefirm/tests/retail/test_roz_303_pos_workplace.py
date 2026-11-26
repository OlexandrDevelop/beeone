# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The screen of the cashier workplace (ROZ-303…ROZ-305): the basket is a draft receipt of the cashier,
scanning, quantity, payment with change and fiscalization, postponed and cancelled receipts, X-report.

Single source of truth: docs/роздріб/робоче-місце-касира.md.
"""

from datetime import date, timedelta

import frappe
from frappe.beeone.registers.posting import Moment

from hivefirm.company.settings import clear_settings_cache
from hivefirm.retail.fiscal.registry import reset_emulators
from hivefirm.retail.page.pos_workplace import pos_workplace as w
from hivefirm.tests.base import HiveFirmTestCase
from hivefirm.tests.factories.company import make_user
from hivefirm.tests.factories.inventory import put_bin_stock, put_stock
from hivefirm.tests.factories.pricing import make_item_price
from hivefirm.tests.factories.products import make_item, make_vat_rate
from hivefirm.tests.factories.retail import make_pos_register


class TestRoz303PosWorkplace(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        frappe.db.set_single_value("HiveFirm Settings", {"use_retail": 1, "use_multi_currency": 1, "allow_negative_stock": 0})
        clear_settings_cache()
        reset_emulators()
        self.cashier = make_user(roles=["Касир"]).name
        self.register = make_pos_register(cashiers=[{"user": self.cashier, "can_close_shift": 1}])
        no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or make_vat_rate(vat_kind="not_object", rate=0).name
        self.item = make_item(vat_rate=no_vat)
        make_item_price(price_type=self.register.price_type, item=self.item.name, uom=self.item.stock_uom, price=25)
        early = Moment(date(2026, 1, 1), timedelta(0), frappe.utils.now_datetime(), "pos303")
        put_stock(self.register.organization, self.register.warehouse, self.item.name, 50, amount=500, moment=early)
        put_bin_stock(self.register.organization, self.register.warehouse, self.item.name, 50, moment=early)
        frappe.set_user(self.cashier)

    def tearDown(self):
        frappe.set_user("Administrator")
        super().tearDown()

    def open(self):
        w.open_shift(self.register.name)
        return w.get_state(self.register.name)

    def test_without_a_shift_the_screen_offers_to_open_it(self):
        state = w.get_state(self.register.name)
        self.assertEqual((state["pos_register"], state["shift"]), (self.register.name, None))
        self.assertRaises(frappe.ValidationError, w.scan, self.register.name, self.item.item_code)
        state = self.open()
        self.assertTrue(state["shift"])
        self.assertTrue(state["can_close_shift"])

    def test_scan_quantity_and_payment_with_change(self):
        state = self.open()
        receipt = w.scan(self.register.name, self.item.item_code)["receipt"]
        self.assertEqual((len(receipt["rows"]), receipt["total"]), (1, 25))
        receipt = w.scan(self.register.name, self.item.item_code, qty=2)["receipt"]
        self.assertEqual((len(receipt["rows"]), receipt["rows"][0]["qty"], receipt["total"]), (1, 3, 75))
        receipt = w.set_qty(receipt["name"], receipt["rows"][0]["idx"], 4)["receipt"]
        self.assertEqual(receipt["total"], 100)
        paid = w.pay(receipt["name"], cash=100, card=0, cash_received=200)
        self.assertEqual((paid["status"], paid["change"]), ("fiscalized", 100))
        self.assertTrue(paid["fiscal_code"].startswith("EMU-"))
        self.assertEqual(frappe.db.get_value("POS Receipt", receipt["name"], ["docstatus", "change"]), (1, 100))
        # the basket is empty for the next customer; the X-report counts the sale
        self.assertIsNone(w.get_state(self.register.name)["receipt"])
        self.assertEqual(float(w.x_report(state["shift"])["sell_cash"]), 100)

    def test_a_text_finds_the_items_to_choose(self):
        self.open()
        other = make_item(item_name=self.item.item_name + " велика")
        found = w.scan(self.register.name, self.item.item_name[:8])
        self.assertIn("choose", found)
        names = {c["item"] for c in found["choose"]}
        self.assertTrue({self.item.name, other.name} <= names)
        price = next(c for c in found["choose"] if c["item"] == self.item.name)
        self.assertEqual((price["price"], price["stock"]), (25, 50))
        receipt = w.add_item(self.register.name, self.item.name, 2)["receipt"]
        self.assertEqual(receipt["total"], 50)
        self.assertRaises(frappe.ValidationError, w.scan, self.register.name, "немає-такого-товару-xyz")

    def test_postpone_resume_and_cancel(self):
        self.open()
        first = w.scan(self.register.name, self.item.item_code)["receipt"]
        w.postpone(first["name"])
        state = w.get_state(self.register.name)
        self.assertIsNone(state["receipt"])
        self.assertEqual([p["name"] for p in state["postponed"]], [first["name"]])
        second = w.scan(self.register.name, self.item.item_code, qty=3)["receipt"]
        self.assertNotEqual(second["name"], first["name"])
        w.resume(first["name"])
        self.assertEqual(w.get_state(self.register.name)["receipt"]["name"], first["name"])
        w.cancel_receipt(first["name"])
        self.assertEqual(frappe.db.get_value("POS Receipt", first["name"], "receipt_status"), "cancelled")
        self.assertIsNone(w.get_state(self.register.name)["receipt"])

    def test_another_cashier_cannot_touch_the_receipt(self):
        self.open()
        receipt = w.scan(self.register.name, self.item.item_code)["receipt"]
        frappe.set_user("Administrator")
        stranger = make_user(roles=["Касир"]).name
        frappe.set_user(stranger)
        self.assertRaises(Exception, w.set_qty, receipt["name"], 1, 5)
