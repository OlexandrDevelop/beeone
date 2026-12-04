# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The screen of the cashier workplace (ROZ-303…ROZ-305): the basket is a draft receipt of the cashier,
scanning, quantity, payment with change and fiscalization, postponed and cancelled receipts, X-report.

Single source of truth: docs/роздріб/робоче-місце-касира.md.
"""

from datetime import date, timedelta

import frappe
from frappe.beeone.registers.posting import Moment

from beeone_app.company.settings import clear_settings_cache
from beeone_app.retail.fiscal.registry import reset_emulators
from beeone_app.retail.page.pos_workplace import pos_workplace as w
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_user
from beeone_app.tests.factories.inventory import put_bin_stock, put_stock
from beeone_app.tests.factories.pricing import make_discount_card, make_item_price
from beeone_app.tests.factories.products import make_item, make_vat_rate
from beeone_app.tests.factories.retail import make_pos_register


class TestRoz303PosWorkplace(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        frappe.db.set_single_value("BeeOne Settings", {"use_retail": 1, "use_multi_currency": 1, "allow_negative_stock": 0})
        clear_settings_cache()
        reset_emulators()
        self.cashier = make_user(roles=["Касир"]).name
        self.register = make_pos_register(cashiers=[{"user": self.cashier, "can_close_shift": 1, "can_refund": 1}])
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

    def manager_pin(self):
        """A manager with a PIN of 6 digits unique for this run (the PINs of the managers are unique)."""
        from uuid import uuid4

        from beeone_app.retail import manager_pin

        frappe.set_user("Administrator")
        pin = str(100000 + uuid4().int % 900000)
        manager_pin.set_manager_pin(pin, make_user(roles=["Керівник"]).name)
        frappe.set_user(self.cashier)
        return pin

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
        frappe.set_user("Administrator")
        other = make_item(item_name=self.item.item_name + " велика")
        # «Поле сканування»: only the items in stock of the register's warehouse are offered (no negative stock here)
        early = Moment(date(2026, 1, 1), timedelta(0), frappe.utils.now_datetime(), "pos303")
        put_stock(self.register.organization, self.register.warehouse, other.name, 5, amount=50, moment=early)
        frappe.set_user(self.cashier)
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
        # a receipt with rows: the cashier cancels it only with the PIN of a manager
        self.assertRaisesRegex(frappe.ValidationError, "лише з PIN керівника", w.cancel_receipt, first["name"])
        w.cancel_receipt(first["name"], manager_pin=self.manager_pin())
        self.assertEqual(frappe.db.get_value("POS Receipt", first["name"], "receipt_status"), "cancelled")
        self.assertIsNone(w.get_state(self.register.name)["receipt"])

    def test_another_cashier_cannot_touch_the_receipt(self):
        self.open()
        receipt = w.scan(self.register.name, self.item.item_code)["receipt"]
        frappe.set_user("Administrator")
        stranger = make_user(roles=["Касир"]).name
        frappe.set_user(stranger)
        self.assertRaises(Exception, w.set_qty, receipt["name"], 1, 5)

    def test_discount_within_the_limit_and_over_it_with_a_manager(self):
        self.open()
        receipt = w.scan(self.register.name, self.item.item_code, qty=4)["receipt"]
        receipt = w.set_discount(receipt["name"], idx=receipt["rows"][0]["idx"], percent=10)["receipt"]
        self.assertEqual(receipt["total"], 90)
        self.assertRaisesRegex(frappe.ValidationError, "перевищує", w.set_discount, receipt["name"], percent=50)
        pin = self.manager_pin()
        self.assertRaisesRegex(frappe.ValidationError, "Невірний PIN керівника", w.set_discount, receipt["name"], percent=50,
                               manager_pin="12345678")
        receipt = w.set_discount(receipt["name"], percent=50, manager_pin=pin)["receipt"]
        self.assertEqual(receipt["total"], 50)
        self.assertEqual(w.clear_discount(receipt["name"])["receipt"]["total"], 100)

    def test_a_scanned_discount_card_gives_its_percent(self):
        frappe.set_user("Administrator")
        card = make_discount_card(card_code="CARD303" + frappe.generate_hash(length=5))
        frappe.set_user(self.cashier)
        self.open()
        w.scan(self.register.name, self.item.item_code, qty=4)
        receipt = w.scan(self.register.name, card.card_code)["receipt"]
        self.assertEqual((receipt["card"], receipt["total"]), (card.name, 95))
        self.assertTrue(any(x["kind"] == "card" for x in w.find_client(card.card_code)))
        receipt = w.set_client(self.register.name, "client", None, receipt["name"])["receipt"]
        self.assertEqual((receipt["card"], receipt["total"]), (None, 100))

    def test_return_by_the_receipt_and_service_cash(self):
        state = self.open()
        receipt = w.scan(self.register.name, self.item.item_code, qty=4)["receipt"]
        sale = w.pay(receipt["name"], cash=100, card=0, cash_received=100)
        found = w.find_sale(sale["fiscal_code"])
        self.assertEqual(found["rows"][0]["qty"], 4)
        self.assertRaises(frappe.ValidationError, w.make_return, self.register.name, found["receipt"], [{"idx": 1, "qty": 5}], "брак")
        done = w.make_return(self.register.name, found["receipt"], [{"idx": 1, "qty": 1}], "брак")
        self.assertEqual(done["amount"], 25)
        self.assertEqual(frappe.db.get_value("POS Return", done["name"], ["docstatus", "receipt_status"]), (1, "fiscalized"))
        self.assertEqual(w.find_sale(sale["fiscal_code"])["rows"][0]["qty"], 3)
        w.make_return(self.register.name, found["receipt"], [{"idx": 1, "qty": 3}], "брак")
        self.assertEqual(frappe.db.get_value("POS Receipt", found["receipt"], "receipt_status"), "returned")
        self.assertRaisesRegex(frappe.ValidationError, "повернено повністю", w.find_sale, sale["fiscal_code"])
        # the service cash-in comes from the cash box of the organization
        from beeone_app.tests.factories.money import post_cash_balance

        frappe.set_user("Administrator")
        post_cash_balance(self.register.organization, "cash", self.register.cash_box, self.register.currency, 1000, date="2026-01-01")
        frappe.set_user(self.cashier)
        moved = w.cash_movement(self.register.name, "service_in", 500, "розмін")
        self.assertEqual(frappe.db.get_value("POS Cash Movement", moved["name"], ["docstatus", "receipt_status"]), (1, "fiscalized"))
        w.cash_movement(self.register.name, "service_out", 200, "інкасація")
        x = w.x_report(state["shift"])
        self.assertEqual((float(x["return_cash"]), float(x["service_in"]), float(x["service_out"])), (100, 500, 200))
