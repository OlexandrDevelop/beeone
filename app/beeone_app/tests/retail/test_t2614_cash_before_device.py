# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2614: «Видача» і повернення готівкою понад залишок каси РРО (а «Внесення» понад залишок каси організації)
відхиляються до будь-якої команди апарата: хмарний провайдер / емулятор (сам виклик) і «Апаратний РРО MG» (prepare).

Single source of truth: docs/роздріб/службове-внесення-видача.md («Перевірки»: «У касі РРО недостатньо готівки:
залишок {x}», для «Внесення» — «У касі „{к}“ недостатньо готівки»; «Контроль залишків»), docs/роздріб/повернення-по-чеку.md
(«У касі РРО недостатньо готівки для повернення: залишок {x}»), docs/роздріб/регістр-гроші-в-касах-рро.md («Контроль»:
виняток — адміністратор з журналом), docs/гроші (право «Проводити з від'ємними залишками грошей»).
"""

from unittest import mock
from uuid import uuid4

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.retail.fiscal import registry
from beeone_app.retail.fiscal.registry import reset_emulators
from beeone_app.retail.page.pos_workplace import pos_workplace as w
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_user
from beeone_app.tests.factories.money import post_cash_balance
from beeone_app.tests.factories.retail import (
    make_fiscal_device_setting,
    make_fiscalized_pos_receipt,
    make_pos_register,
    make_pos_shift,
)
from beeone_app.tests.retail.test_t2613_mg_cash_return import PAY, TAX, io_answer

MOVEMENT, RETURN = "POS Cash Movement", "POS Return"
POS_SHORT = "У касі РРО недостатньо готівки: залишок {0}"
RETURN_SHORT = "У касі РРО недостатньо готівки для повернення: залишок {0}"
BOX_SHORT = "У касі „.+“ недостатньо готівки"


def no_device():
    """Any command of the fiscal device fails the test: the refusal must come before it."""
    return mock.patch.object(registry, "resolve_device", side_effect=AssertionError("the device was called"))


class TestT2614CashBeforeDevice(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        frappe.db.set_single_value("BeeOne Settings", {"use_retail": 1, "use_multi_currency": 1})
        clear_settings_cache()
        reset_emulators()

    def tearDown(self):
        frappe.set_user("Administrator")
        super().tearDown()

    def cloud(self, roles=("Касир",)):
        """A register on the emulator (as the cloud providers), its shift open, the cash box of the organization 1000."""
        self.cashier = make_user(roles=list(roles)).name
        self.register = make_pos_register(allow_negative_stock=1, cashiers=[
            {"user": self.cashier, "can_close_shift": 1, "can_refund": 1}])
        post_cash_balance(self.register.organization, "cash", self.register.cash_box, self.register.currency, 1000,
                          date="2026-01-01")
        frappe.set_user(self.cashier)
        self.shift = w.open_shift(self.register.name)["name"]

    def mg(self):
        self.cashier = make_user(roles=["Касир"]).name
        self.register = make_pos_register(allow_negative_stock=1, cashiers=[
            {"user": self.cashier, "can_close_shift": 1, "can_refund": 1}])
        setting = make_fiscal_device_setting(organization=self.register.organization, provider="mg_helpmicro",
                                             device_operator=1, device_password="secret-2614")
        frappe.db.set_value("POS Register", self.register.name, "fiscal_device", setting.name)
        post_cash_balance(self.register.organization, "cash", self.register.cash_box, self.register.currency, 1000,
                          date="2026-01-01")
        self.shift = make_pos_shift(pos_register=self.register.name, cashier=self.cashier).name
        frappe.set_user(self.cashier)

    def sale(self, mg=False):
        """A posted fiscalized receipt of 100 in cash in the shift: 100 of cash in the POS register."""
        frappe.set_user("Administrator")
        doc = make_fiscalized_pos_receipt(shift=self.shift, posting_date=frappe.utils.nowdate(),
                                          posting_time=frappe.utils.nowtime())
        if mg:
            frappe.db.set_value("Item", doc.inventory[0].item, "item_code",
                                str(int(doc.receipt_uid.replace("-", "")[:10], 16)))
        frappe.set_user(self.cashier)
        return doc

    def movements(self):
        return frappe.db.count(MOVEMENT, {"pos_register": self.register.name})

    def requests(self):
        return frappe.db.count("POS Event Log", {"event": "fiscal.request", "pos_register": self.register.name})

    # ------------------------------------------------------------ cloud providers / emulator

    def test_cloud_cash_out_and_return_over_balance_refused_before_device(self):
        """AC1/AC2: the cash out over the POS cash and the cash refund over it are refused without the device call;
        within the balance both work as before."""
        self.cloud()
        sale = self.sale()
        with no_device():
            self.assertRaisesRegex(frappe.ValidationError, POS_SHORT.format("100.00"), w.cash_movement,
                                   self.register.name, "service_out", 100.01)
        self.assertEqual(self.movements(), 0)

        done = w.cash_movement(self.register.name, "service_out", 60)
        self.assertEqual(frappe.db.get_value(MOVEMENT, done["name"], ["docstatus", "receipt_status"]), (1, "fiscalized"))

        rows = [{"idx": 1, "qty": sale.inventory[0].qty}]
        with no_device():
            self.assertRaisesRegex(frappe.ValidationError, RETURN_SHORT.format("40.00"), w.make_return,
                                   self.register.name, sale.name, rows, "брак")
        self.assertEqual(frappe.db.count(RETURN, {"receipt": sale.name}), 0)

        # the rest of the cash back to 100: the refund of 100 in cash works as before
        w.cash_movement(self.register.name, "service_in", 60)
        done = w.make_return(self.register.name, sale.name, rows, "брак")
        self.assertEqual(frappe.db.get_value(RETURN, done["name"], ["docstatus", "receipt_status"]), (1, "fiscalized"))

    def test_cloud_cash_in_over_cash_box_refused_before_device(self):
        """«Внесення» takes the cash from the cash box of the organization: over its balance it is refused first."""
        self.cloud()
        with no_device():
            self.assertRaisesRegex(frappe.ValidationError, BOX_SHORT, w.cash_movement, self.register.name,
                                   "service_in", 1000.01)
        self.assertEqual(self.movements(), 0)
        done = w.cash_movement(self.register.name, "service_in", 1000)
        self.assertEqual(frappe.db.get_value(MOVEMENT, done["name"], "docstatus"), 1)

    def test_rights_of_negative_balance_as_in_docs(self):
        """AC2: «Адміністратор» (a person, with the journal) passes the POS register, «Керівник» the cash box; the
        posting itself decides as before."""
        self.cloud(roles=("Касир", "Адміністратор", "Керівник"))
        logs = frappe.db.count("Activity Log", {"subject": ["like", f"%{self.register.name}%"]})
        done = w.cash_movement(self.register.name, "service_out", 30)
        self.assertEqual(frappe.db.get_value(MOVEMENT, done["name"], "docstatus"), 1)
        self.assertEqual(frappe.db.count("Activity Log", {"subject": ["like", f"%{self.register.name}%"]}), logs + 1)
        done = w.cash_movement(self.register.name, "service_in", 1500)
        self.assertEqual(frappe.db.get_value(MOVEMENT, done["name"], "docstatus"), 1)

    def test_builtin_administrator_has_no_exception(self):
        """The built-in «Administrator» holds every role but no exception of the POS register (retail.balances.allow)."""
        from beeone_app.retail import balances
        from beeone_app.retail.doctype.pos_cash_movement import pos_cash_movement_movements as moves

        self.cloud()
        frappe.set_user("Administrator")
        doc = w._new_movement(self.register.name, self.shift, "service_out", 1, None)
        self.assertRaisesRegex(frappe.ValidationError, POS_SHORT.format("0.00"), balances.check_before_device,
                               moves.pos_cash_rows(doc))

    # ------------------------------------------------------------ «Апаратний РРО MG»: no task is prepared

    def test_mg_cash_out_and_return_over_balance_refused_before_task(self):
        self.mg()
        sale = self.sale(mg=True)
        before = self.requests()
        with no_device():
            self.assertRaisesRegex(frappe.ValidationError, POS_SHORT.format("100.00"), w.cash_movement,
                                   self.register.name, "service_out", 150)
            self.assertRaisesRegex(frappe.ValidationError, BOX_SHORT, w.cash_movement, self.register.name,
                                   "service_in", 2000)
        self.assertEqual((self.requests(), self.movements()), (before, 0))

        # within the balance: the task as before; after the confirmation the POS register is empty
        task = w.cash_movement(self.register.name, "service_out", 100, session_id=str(uuid4()))["task"]
        w.confirm_cash_movement(self.register.name, frappe.as_json(io_answer(task)))
        before = self.requests()
        with no_device():
            self.assertRaisesRegex(frappe.ValidationError, RETURN_SHORT.format("0.00"), w.make_return,
                                   self.register.name, sale.name, [{"idx": 1, "qty": sale.inventory[0].qty}], "брак",
                                   tax=TAX, pay_table=PAY)
        self.assertEqual(self.requests(), before)
        self.assertEqual(frappe.db.count(RETURN, {"receipt": sale.name}), 0)
