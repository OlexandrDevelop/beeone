# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2607: the PIN of the cashier manager (right `cashier_manager_pin`) — 4–6 digits, only its hash in `__Auth`, set by
the manager or an administrator; the discount over the limit, the return and the cancel of a receipt in the cashier
workplace are confirmed by the PIN only; a wrong PIN is refused and counted per register and shift.

Single source of truth: docs/роздріб/робоче-місце-касира.md («PIN керівника»), docs/адміністрування/профілі-доступу.md
(`cashier_manager_pin`), docs/роздріб/журнал-дій-каси.md («Маскування»).
"""

import json
from datetime import date, timedelta
from unittest.mock import patch
from uuid import uuid4

import frappe
from frappe.beeone.registers.posting import Moment
from frappe.query_builder import Table
from frappe.utils.password import check_password

from beeone_app.company.settings import clear_settings_cache
from beeone_app.retail import manager_pin as pins
from beeone_app.retail.fiscal.registry import reset_emulators
from beeone_app.retail.page.pos_workplace import pos_workplace as w
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_user
from beeone_app.tests.factories.inventory import put_bin_stock, put_stock
from beeone_app.tests.factories.pricing import make_item_price
from beeone_app.tests.factories.products import make_item, make_vat_rate
from beeone_app.tests.factories.retail import make_pos_register

Auth = Table("__Auth")


def new_pin(digits=6):
    """A PIN of this run: the PINs of the managers are unique, a committed one of another run must not match."""
    low = 10 ** (digits - 1)
    return str(low + uuid4().int % (9 * low))


class TestT2607ManagerPin(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        # a refusal commits its `perm.denied` (it must outlive the error); here the rollback of the test takes it back
        commit = patch.object(frappe.db, "commit")
        self.commit = commit.start()
        self.addCleanup(commit.stop)
        frappe.set_user("Administrator")
        frappe.db.set_single_value("BeeOne Settings", {"use_retail": 1, "use_multi_currency": 1, "allow_negative_stock": 0})
        clear_settings_cache()
        reset_emulators()
        self.assertEqual(frappe.db.db_type, "postgres")
        self.cashier = make_user(roles=["Касир"]).name
        self.register = make_pos_register(cashiers=[{"user": self.cashier, "can_close_shift": 1, "can_refund": 0}])
        no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or make_vat_rate(vat_kind="not_object", rate=0).name
        self.item = make_item(vat_rate=no_vat)
        make_item_price(price_type=self.register.price_type, item=self.item.name, uom=self.item.stock_uom, price=25)
        early = Moment(date(2026, 1, 1), timedelta(0), frappe.utils.now_datetime(), "t2607")
        put_stock(self.register.organization, self.register.warehouse, self.item.name, 50, amount=500, moment=early)
        put_bin_stock(self.register.organization, self.register.warehouse, self.item.name, 50, moment=early)
        self.manager = make_user(roles=["Керівник"])
        self.manager.new_password = "Manager-Pass-2607"
        self.manager.save()
        self.manager = self.manager.name
        self.pin = new_pin()
        pins.set_manager_pin(self.pin, self.manager)
        self.sid = str(uuid4())
        frappe.set_user(self.cashier)

    def tearDown(self):
        frappe.set_user("Administrator")
        super().tearDown()

    # ------------------------------------------------------------ helpers

    def open(self):
        w.open_shift(self.register.name, session_id=self.sid)
        return w.get_state(self.register.name)["shift"]

    def basket(self, qty=4):
        return w.add_item(self.register.name, self.item.name, qty)["receipt"]

    def auth_rows(self, user):
        return (frappe.qb.from_(Auth).select(Auth.fieldname, Auth.password, Auth.encrypted)
                .where((Auth.doctype == "User") & (Auth.name == user)).run(as_dict=True))

    def events(self, event):
        rows = frappe.get_all("POS Event Log", filters={"event": event, "session_id": self.sid},
                              fields=["level", "message", "data", "user", "shift"], order_by="server_time asc, creation asc",
                              ignore_permissions=True)
        for row in rows:
            row.data = (json.loads(row.data) if isinstance(row.data, str) else row.data) if row.data else {}
        return rows

    def journal_text(self):
        everything = frappe.get_all("POS Event Log", filters={"session_id": self.sid}, fields=["data", "message"],
                                    ignore_permissions=True)
        return json.dumps(everything, default=str, ensure_ascii=False)

    # ------------------------------------------------------------ storage and setting

    def test_the_pin_is_only_a_hash_in_auth_and_the_login_password_stays(self):
        frappe.set_user("Administrator")
        [row] = [r for r in self.auth_rows(self.manager) if r.fieldname == pins.PIN_FIELD]
        self.assertEqual(row.encrypted, 0)
        self.assertNotIn(self.pin, row.password)
        self.assertTrue(row.password.startswith("$pbkdf2-sha256$"))
        # no field of the User keeps it, and the login password is untouched
        self.assertFalse(frappe.db.has_column("User", pins.PIN_FIELD))
        self.assertNotIn(self.pin, json.dumps(frappe.get_doc("User", self.manager).as_dict(), default=str))
        self.assertEqual(check_password(self.manager, "Manager-Pass-2607"), self.manager)
        self.assertRaises(frappe.AuthenticationError, check_password, self.manager, self.pin)
        # the state tells only whether there is a PIN
        self.assertEqual(pins.pin_state(self.manager), {"has_right": True, "has_pin": True})
        # a change rewrites the one hash
        other = new_pin(4)
        pins.set_manager_pin(other, self.manager)
        self.assertEqual(len([r for r in self.auth_rows(self.manager) if r.fieldname == pins.PIN_FIELD]), 1)
        self.assertEqual(pins.find_manager(other), self.manager)
        self.assertIsNone(pins.find_manager(self.pin))
        self.assertEqual(check_password(self.manager, "Manager-Pass-2607"), self.manager)

    def test_the_format_is_four_to_six_digits(self):
        frappe.set_user(self.manager)
        for bad in ("123", "1234567", "12a4", "", " ", "١٢٣٤"):
            self.assertRaisesRegex(frappe.ValidationError, "від 4 до 6 цифр", pins.set_manager_pin, bad)
        for good in (new_pin(4), new_pin(5), new_pin(6)):
            pins.set_manager_pin(good)
            self.assertEqual(pins.find_manager(good), self.manager)

    def test_who_sets_the_pin(self):
        frappe.set_user("Administrator")
        other_manager = make_user(roles=["Керівник"]).name
        admin = make_user(roles=["Адміністратор"]).name
        # a cashier has no right to a PIN, not even from an administrator
        frappe.set_user(self.cashier)
        self.assertRaisesRegex(frappe.ValidationError, "не має права", pins.set_manager_pin, new_pin())
        frappe.set_user(admin)
        self.assertRaisesRegex(frappe.ValidationError, "не має права", pins.set_manager_pin, new_pin(), self.cashier)
        # a manager sets only own PIN
        frappe.set_user(other_manager)
        self.assertRaises(frappe.PermissionError, pins.set_manager_pin, new_pin(), self.manager)
        self.assertRaises(frappe.PermissionError, pins.remove_manager_pin, self.manager)
        self.assertRaises(frappe.PermissionError, pins.pin_state, self.manager)
        own = new_pin()
        pins.set_manager_pin(own)
        self.assertEqual(pins.find_manager(own), other_manager)
        # an administrator sets and removes the PIN of any manager
        frappe.set_user(admin)
        again = new_pin()
        pins.set_manager_pin(again, other_manager)
        self.assertEqual(pins.find_manager(again), other_manager)
        pins.remove_manager_pin(other_manager)
        self.assertIsNone(pins.find_manager(again))
        self.assertEqual(pins.pin_state(other_manager), {"has_right": True, "has_pin": False})

    def test_two_managers_cannot_have_one_pin(self):
        frappe.set_user("Administrator")
        other_manager = make_user(roles=["Керівник"]).name
        self.assertRaisesRegex(frappe.ValidationError, "уже використовується", pins.set_manager_pin, self.pin, other_manager)
        # the same PIN again for its own manager is fine
        pins.set_manager_pin(self.pin, self.manager)
        self.assertEqual(pins.find_manager(self.pin), self.manager)

    def test_a_disabled_manager_or_one_without_the_right_confirms_nothing(self):
        frappe.set_user("Administrator")
        frappe.db.set_value("User", self.manager, "enabled", 0)
        self.assertIsNone(pins.find_manager(self.pin))
        frappe.db.set_value("User", self.manager, "enabled", 1)
        self.assertEqual(pins.find_manager(self.pin), self.manager)
        frappe.db.delete("Has Role", {"parent": self.manager, "role": "Керівник"})
        frappe.clear_cache(user=self.manager)
        self.assertIsNone(pins.find_manager(self.pin))

    # ------------------------------------------------------------ the operations of the cashier

    def test_discount_over_the_limit_with_the_pin_only(self):
        self.open()
        receipt = self.basket()
        self.assertRaisesRegex(frappe.ValidationError, "перевищує", w.set_discount, receipt["name"], percent=50,
                               session_id=self.sid)
        self.commit.reset_mock()
        self.assertRaisesRegex(frappe.ValidationError, "Невірний PIN керівника", w.set_discount, receipt["name"],
                               percent=50, manager_pin=new_pin(), session_id=self.sid)
        # the refusal is committed before the error rolls the request back
        self.commit.assert_called()
        self.assertEqual(frappe.db.get_value("POS Receipt", receipt["name"], "document_amount"), 100)
        receipt = w.set_discount(receipt["name"], percent=50, manager_pin=self.pin, session_id=self.sid)["receipt"]
        self.assertEqual(receipt["total"], 50)
        [event] = self.events("cart.discount")
        self.assertEqual((event.data["manager_override"], event.data["manager"]), (True, self.manager))
        [denied] = self.events("perm.denied")
        self.assertEqual((denied.level, denied.data["action"], denied.data["right"], denied.data["attempts"]),
                         ("warning", "discount", "cashier_manager_pin", 1))
        self.assertNotIn(self.pin, self.journal_text())

    def test_return_without_the_right_with_the_pin_only(self):
        self.open()
        receipt = self.basket()
        sale = w.pay(receipt["name"], cash=100, card=0, cash_received=100)
        rows = [{"idx": 1, "qty": 1}]
        self.assertRaisesRegex(frappe.ValidationError, "Немає права оформлювати повернення", w.make_return,
                               self.register.name, receipt["name"], rows, "брак", session_id=self.sid)
        self.assertRaisesRegex(frappe.ValidationError, "Невірний PIN керівника", w.make_return, self.register.name,
                               receipt["name"], rows, "брак", "cash", "0000" if self.pin != "0000" else "0001",
                               session_id=self.sid)
        self.assertEqual(frappe.db.count("POS Return", {"receipt": receipt["name"]}), 0)
        done = w.make_return(self.register.name, receipt["name"], rows, "брак", "cash", self.pin, session_id=self.sid)
        self.assertEqual(frappe.db.get_value("POS Return", done["name"], "docstatus"), 1)
        [confirm] = self.events("refund.confirm")
        self.assertEqual((confirm.data["manager_override"], confirm.data["manager"]), (True, self.manager))
        self.assertTrue(sale["fiscal_code"])
        self.assertNotIn(self.pin, self.journal_text())

    def test_cancel_of_a_receipt_with_rows_needs_the_pin(self):
        self.open()
        # an empty basket goes without a PIN
        empty = w.scan(self.register.name, self.item.item_code)["receipt"]
        w.remove_row(empty["name"], empty["rows"][0]["idx"])
        w.cancel_receipt(empty["name"], session_id=self.sid)
        self.assertEqual(frappe.db.get_value("POS Receipt", empty["name"], "receipt_status"), "cancelled")
        receipt = self.basket()
        self.assertRaisesRegex(frappe.ValidationError, "лише з PIN керівника", w.cancel_receipt, receipt["name"],
                               session_id=self.sid)
        self.assertRaisesRegex(frappe.ValidationError, "Невірний PIN керівника", w.cancel_receipt, receipt["name"],
                               new_pin(), self.sid)
        self.assertEqual(frappe.db.get_value("POS Receipt", receipt["name"], "receipt_status"), "draft")
        w.cancel_receipt(receipt["name"], self.pin, self.sid)
        self.assertEqual(frappe.db.get_value("POS Receipt", receipt["name"], "receipt_status"), "cancelled")
        [cancel] = self.events("cart.cancel")
        self.assertEqual((cancel.data["manager_override"], cancel.data["manager"]), (True, self.manager))
        self.assertNotIn(self.pin, self.journal_text())

    def test_a_manager_at_the_register_cancels_without_a_pin(self):
        frappe.set_user("Administrator")
        frappe.get_doc("User", self.manager).add_roles("Касир")
        register = frappe.get_doc("POS Register", self.register.name)
        register.append("cashiers", {"user": self.manager, "can_close_shift": 1})
        register.save()
        frappe.set_user(self.manager)
        self.open()
        receipt = self.basket()
        w.cancel_receipt(receipt["name"])
        self.assertEqual(frappe.db.get_value("POS Receipt", receipt["name"], "receipt_status"), "cancelled")

    # ------------------------------------------------------------ the attempts

    def test_five_wrong_pins_lock_the_register_in_the_shift(self):
        shift = self.open()
        receipt = self.basket()
        wrong = [new_pin() for _ in range(pins.MAX_ATTEMPTS)]
        wrong = [p if p != self.pin else str(int(p) % 999999 + 100000) for p in wrong]
        for attempt in wrong[:-1]:
            self.assertRaisesRegex(frappe.ValidationError, "Невірний PIN керівника", w.set_discount, receipt["name"],
                                   percent=50, manager_pin=attempt, session_id=self.sid)
        # a right PIN before the lock zeroes the counter
        w.set_discount(receipt["name"], percent=30, manager_pin=self.pin, session_id=self.sid)
        self.assertEqual(pins.failed_attempts(self.register.name, shift), 0)
        for attempt in wrong[:-1]:
            self.assertRaises(frappe.ValidationError, w.set_discount, receipt["name"], percent=50, manager_pin=attempt)
        self.assertRaisesRegex(frappe.ValidationError, "заблоковано на 15 хв", w.set_discount, receipt["name"],
                               percent=50, manager_pin=wrong[-1], session_id=self.sid)
        # locked: the right PIN is refused too, and the receipt keeps its discount
        self.assertRaisesRegex(frappe.ValidationError, "заблоковано на 15 хв", w.set_discount, receipt["name"],
                               percent=50, manager_pin=self.pin, session_id=self.sid)
        self.assertRaisesRegex(frappe.ValidationError, "заблоковано", w.cancel_receipt, receipt["name"], self.pin, self.sid)
        self.assertEqual(frappe.db.get_value("POS Receipt", receipt["name"], "receipt_status"), "draft")
        self.assertEqual(pins.failed_attempts(self.register.name, shift), pins.MAX_ATTEMPTS)
        key = frappe.cache.make_key(pins._attempts_key(self.register.name, shift))
        self.assertTrue(0 < frappe.cache.ttl(key) <= pins.LOCK_SECONDS)
        # another register (or shift) is not locked
        self.assertEqual(pins.failed_attempts(self.register.name, "another-shift"), 0)
        self.assertEqual(pins.check(self.pin, "another-register", shift), self.manager)
        denied = self.events("perm.denied")
        self.assertEqual([d.data["attempts"] for d in denied], [1, 2, 3, 4] + [pins.MAX_ATTEMPTS] * 3)
        text = self.journal_text()
        self.assertNotIn(self.pin, text)
        for attempt in wrong:
            self.assertNotIn(attempt, text)
        # the lock passes with its time
        frappe.cache.delete_value(pins._attempts_key(self.register.name, shift))
        receipt = w.set_discount(receipt["name"], percent=50, manager_pin=self.pin, session_id=self.sid)["receipt"]
        self.assertEqual(receipt["total"], 50)
