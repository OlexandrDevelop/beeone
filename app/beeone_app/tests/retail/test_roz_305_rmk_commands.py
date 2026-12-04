# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""ROZ-305: the commands of the cashier workplace — open the shift, X-report, close the shift with the counted cash,
service cash-in / cash-out, return by the receipt, copy of the receipt, the drawer, the diagnostics, exit; the PIN of
the manager and the events of the journal of the cash desk.

Single source of truth: docs/роздріб/робоче-місце-касира.md («Команди (кнопки)», «Кроки алгоритму», «Права»),
docs/роздріб/журнал-дій-каси.md («Події», «Маскування», «Перегляд»), docs/роздріб/зміна.md (А1–А3).
"""

import json
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlencode
from uuid import uuid4

import frappe
from frappe.beeone.registers.posting import Moment

from beeone_app.company.settings import clear_settings_cache
from beeone_app.retail.fiscal.registry import reset_emulators
from beeone_app.retail.page.pos_workplace import pos_workplace as w
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_user
from beeone_app.tests.factories.inventory import put_bin_stock, put_stock
from beeone_app.tests.factories.money import post_cash_balance
from beeone_app.tests.factories.pricing import make_item_price
from beeone_app.tests.factories.products import make_item, make_vat_rate
from beeone_app.tests.factories.retail import make_pos_register

# a PIN of 6 digits of this run: the PINs of the managers are unique, a committed one of another run must not match
MANAGER_PIN = str(100000 + uuid4().int % 900000)


class TestRoz305RmkCommands(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        frappe.db.set_single_value("BeeOne Settings", {"use_retail": 1, "use_multi_currency": 1, "allow_negative_stock": 0})
        clear_settings_cache()
        reset_emulators()
        self.assertEqual(frappe.db.db_type, "postgres")
        self.cashier = make_user(roles=["Касир"]).name
        # a second cashier of the same register without the rights «Закривати зміну» and «Повернення»
        self.junior = make_user(roles=["Касир"]).name
        self.register = make_pos_register(cashiers=[
            {"user": self.cashier, "can_close_shift": 1, "can_refund": 1},
            {"user": self.junior, "can_close_shift": 0, "can_refund": 0},
        ])
        no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or make_vat_rate(vat_kind="not_object", rate=0).name
        self.item = make_item(vat_rate=no_vat)
        make_item_price(price_type=self.register.price_type, item=self.item.name, uom=self.item.stock_uom, price=25)
        early = Moment(date(2026, 1, 1), timedelta(0), frappe.utils.now_datetime(), "pos305")
        put_stock(self.register.organization, self.register.warehouse, self.item.name, 50, amount=500, moment=early)
        put_bin_stock(self.register.organization, self.register.warehouse, self.item.name, 50, moment=early)
        self.sid = str(uuid4())
        frappe.set_user(self.cashier)

    def tearDown(self):
        frappe.set_user("Administrator")
        super().tearDown()

    # ------------------------------------------------------------ helpers

    def open(self):
        w.open_shift(self.register.name, session_id=self.sid)
        return w.get_state(self.register.name)["shift"]

    def sell(self, qty=4):
        """A fiscalized receipt of 25 × qty paid in cash."""
        receipt = w.add_item(self.register.name, self.item.name, qty)["receipt"]
        return w.pay(receipt["name"], cash=25 * qty, card=0, cash_received=25 * qty)

    def events(self, event, session_id=None):
        filters = {"event": event, "pos_register": self.register.name}
        if session_id:
            filters["session_id"] = session_id
        rows = frappe.get_all("POS Event Log", filters=filters, fields=["session_id", "shift", "document_type", "document",
                                                                        "level", "message", "data", "user"],
                              order_by="server_time asc, creation asc", ignore_permissions=True)
        for row in rows:
            row.data = (json.loads(row.data) if isinstance(row.data, str) else row.data) if row.data else {}
        return rows

    def manager(self):
        from beeone_app.retail import manager_pin

        frappe.set_user("Administrator")
        manager = make_user(roles=["Керівник"])
        manager_pin.set_manager_pin(MANAGER_PIN, manager.name)
        frappe.set_user(self.cashier)
        return manager.name

    # ------------------------------------------------------------ the shift

    def test_open_shift(self):
        self.assertIsNone(w.get_state(self.register.name)["shift"])
        shift = self.open()
        self.assertEqual(frappe.db.get_value("POS Shift", shift, ["shift_state", "pos_register", "cashier"]),
                         ("open", self.register.name, self.cashier))
        [event] = self.events("shift.open", self.sid)
        self.assertEqual((event.shift, event.document_type, event.document, event.user), (shift, "POS Shift", shift, self.cashier))
        # only one open shift on the register (docs «Команди»: немає відкритої зміни)
        self.assertRaises(frappe.ValidationError, w.open_shift, self.register.name)

    def test_x_report(self):
        shift = self.open()
        self.sell(qty=2)
        x = w.x_report(shift, session_id=self.sid)
        self.assertEqual((float(x["sell_cash"]), int(x["receipts_count"])), (50, 1))
        self.assertEqual(frappe.db.get_value("POS Shift", shift, "shift_state"), "open")
        [event] = self.events("shift.x_report", self.sid)
        self.assertEqual((event.shift, event.data["sell_cash"]), (shift, 50))
        # the workplace still sells after the X-report
        self.assertEqual(self.sell(qty=1)["status"], "fiscalized")

    def test_close_shift_with_cash(self):
        shift = self.open()
        self.sell(qty=4)
        expected = w.expected_cash(shift)["expected_cash"]
        closed = w.close_shift(shift, expected - 10, session_id=self.sid)
        self.assertEqual((closed["shift_state"], closed["cash_difference"]), ("closed", -10))
        self.assertTrue(closed["z_report_no"])
        row = frappe.db.get_value("POS Shift", shift, ["shift_state", "counted_cash", "cash_difference"], as_dict=True)
        self.assertEqual((row.shift_state, row.counted_cash, row.cash_difference), ("closed", expected - 10, -10))
        [event] = self.events("shift.close", self.sid)
        self.assertEqual((event.data["counted_cash"], event.data["cash_difference"], event.data["expected_cash"]),
                         (expected - 10, -10, expected))
        self.assertEqual(event.data["z_report_no"], closed["z_report_no"])
        self.assertIsNone(w.get_state(self.register.name)["shift"])

    def test_close_requires_right(self):
        shift = self.open()
        frappe.set_user(self.junior)
        self.assertFalse(w.get_state(self.register.name)["can_close_shift"])
        self.assertRaisesRegex(frappe.ValidationError, "немає права закривати зміну", w.close_shift, shift, 0, self.sid)
        frappe.set_user(self.cashier)
        self.assertEqual(frappe.db.get_value("POS Shift", shift, "shift_state"), "open")
        [event] = self.events("perm.denied", self.sid)
        self.assertEqual((event.level, event.user, event.shift), ("warning", self.junior, shift))
        self.assertFalse(self.events("shift.close"))
        # a user who is not a cashier of the register cannot touch its shift at all
        frappe.set_user("Administrator")
        stranger = make_user(roles=["Касир"]).name
        frappe.set_user(stranger)
        self.assertRaises(frappe.ValidationError, w.close_shift, shift, 0)

    def test_cash_in_out(self):
        frappe.set_user("Administrator")
        post_cash_balance(self.register.organization, "cash", self.register.cash_box, self.register.currency, 1000, date="2026-01-01")
        frappe.set_user(self.cashier)
        shift = self.open()
        cash_in = w.cash_movement(self.register.name, "service_in", 500, "розмін", session_id=self.sid)
        cash_out = w.cash_movement(self.register.name, "service_out", 200, "інкасація", session_id=self.sid)
        for moved, kind in ((cash_in, "service_in"), (cash_out, "service_out")):
            self.assertEqual(frappe.db.get_value("POS Cash Movement", moved["name"], ["docstatus", "receipt_status", "operation_kind", "shift"]),
                             (1, "fiscalized", kind, shift))
        [event_in] = self.events("shift.cash_in", self.sid)
        [event_out] = self.events("shift.cash_out", self.sid)
        self.assertEqual((event_in.document_type, event_in.document, event_in.data["amount"], event_in.data["purpose"]),
                         ("POS Cash Movement", cash_in["name"], 500, "розмін"))
        self.assertEqual((event_out.document, event_out.data["amount"]), (cash_out["name"], 200))
        x = w.x_report(shift)
        self.assertEqual((float(x["service_in"]), float(x["service_out"]), float(x["expected_cash"])), (500, 200, 300))
        self.assertRaisesRegex(frappe.ValidationError, "Вкажіть суму", w.cash_movement, self.register.name, "service_in", 0)

    # ------------------------------------------------------------ return, copy, PIN of the manager

    def test_refund_by_receipt(self):
        self.open()
        sale = self.sell(qty=4)
        found = w.find_sale(sale["fiscal_code"], self.register.name, self.sid)
        self.assertEqual([(r["idx"], r["qty"]) for r in found["rows"]], [(1, 4)])
        done = w.make_return(self.register.name, found["receipt"], [{"idx": 1, "qty": 1}], "брак", session_id=self.sid)
        self.assertEqual(done["amount"], 25)
        ret = frappe.db.get_value("POS Return", done["name"], ["docstatus", "receipt_status", "receipt"], as_dict=True)
        self.assertEqual((ret.docstatus, ret.receipt_status, ret.receipt), (1, "fiscalized", found["receipt"]))
        self.assertEqual(w.find_sale(sale["fiscal_code"])["rows"][0]["qty"], 3)
        self.assertEqual(len(self.events("refund.find", self.sid)), 1)
        [confirm] = self.events("refund.confirm", self.sid)
        self.assertEqual((confirm.document, confirm.data["amount"], confirm.data["rows"], confirm.data["manager_override"]),
                         (done["name"], 25, [{"idx": 1, "qty": 1}], False))

        # without `can_refund` → refusal and `perm.denied`; the PIN of a manager allows it once
        frappe.set_user(self.junior)
        self.assertRaisesRegex(frappe.ValidationError, "Немає права оформлювати повернення", w.make_return,
                               self.register.name, found["receipt"], [{"idx": 1, "qty": 1}], "брак", session_id=self.sid)
        self.assertEqual(len(self.events("perm.denied", self.sid)), 1)
        self.assertEqual(frappe.db.count("POS Return", {"receipt": found["receipt"], "docstatus": 1}), 1)
        frappe.set_user(self.cashier)
        manager = self.manager()
        frappe.set_user(self.junior)
        self.assertRaisesRegex(frappe.ValidationError, "Невірний PIN керівника", w.make_return, self.register.name,
                               found["receipt"], [{"idx": 1, "qty": 1}], "брак", "cash", "12a4")
        done = w.make_return(self.register.name, found["receipt"], [{"idx": 1, "qty": 1}], "брак", "cash", MANAGER_PIN,
                             session_id=self.sid)
        self.assertEqual(frappe.db.get_value("POS Return", done["name"], "docstatus"), 1)
        confirm = self.events("refund.confirm", self.sid)[-1]
        self.assertEqual((confirm.data["manager_override"], confirm.data["manager"]), (True, manager))
        self.assertNotIn(MANAGER_PIN, json.dumps(confirm.data))

    def test_receipt_copy(self):
        self.open()
        self.assertRaisesRegex(frappe.ValidationError, "немає фіскалізованого чека", w.receipt_copy, self.register.name)
        self.sell(qty=1)
        last = self.sell(qty=2)
        name = frappe.db.get_value("POS Receipt", {"fiscal_code": last["fiscal_code"]})
        copy = w.receipt_copy(self.register.name, session_id=self.sid)
        self.assertEqual((copy["receipt"], copy["fiscal_code"], copy["task"]), (name, last["fiscal_code"], None))
        self.assertIn("format=pos_receipt_copy", copy["print_url"])
        self.assertIn(urlencode({"name": name}), copy["print_url"])
        [event] = self.events("receipt.copy", self.sid)
        self.assertEqual((event.document_type, event.document, event.data["via"]), ("POS Receipt", name, "print"))
        # a copy changes nothing in the receipt
        self.assertEqual(frappe.db.get_value("POS Receipt", name, ["docstatus", "receipt_status"]), (1, "fiscalized"))

    def test_manager_pin_logged_without_pin(self):
        self.open()
        receipt = w.add_item(self.register.name, self.item.name, 4)["receipt"]
        self.assertRaisesRegex(frappe.ValidationError, "перевищує", w.set_discount, receipt["name"], percent=50)
        manager = self.manager()
        receipt = w.set_discount(receipt["name"], percent=50, manager_pin=MANAGER_PIN, session_id=self.sid)["receipt"]
        self.assertEqual(receipt["total"], 50)
        [event] = self.events("cart.discount", self.sid)
        self.assertEqual((event.data["manager_override"], event.data["manager"], event.data["percent"]), (True, manager, 50))
        everything = frappe.get_all("POS Event Log", filters={"session_id": self.sid}, fields=["data", "message"], ignore_permissions=True)
        self.assertNotIn(MANAGER_PIN, json.dumps(everything, default=str))
        self.assertNotIn("manager_pin", event.data)

    # ------------------------------------------------------------ drawer, diagnostics, exit

    def test_open_drawer(self):
        self.open()
        self.assertRaisesRegex(frappe.ValidationError, "Грошова скринька не підключена", w.open_drawer, self.register.name, self.sid)
        self.assertEqual(self.events("agent.drawer", self.sid)[0].data["supported"], False)
        # the cash program paired with the register serves the drawer (`drawer/open`, docs/роздріб/програма-каси.md)
        from beeone_app.retail import agent

        agent_id = str(uuid4())
        agent.pair(agent.pairing_token(self.register.name), agent_id, "1.0.0", "windows", "POS-305")
        self.assertEqual(w.open_drawer(self.register.name, self.sid), {"command": "drawer/open", "agent_id": agent_id})
        self.assertEqual(self.events("agent.drawer", self.sid)[-1].data["supported"], True)

    def test_diagnostics_returns_session(self):
        shift = self.open()
        page_state = {"route": "pos-workplace", "receipt": None, "last_error": {"message": "Штрихкод 1 не знайдено"},
                      "manager_password": "secret-305", "manager_pin": "4305"}
        answer = w.send_diagnostics(self.register.name, self.sid, json.dumps(page_state))
        self.assertEqual(answer["session_id"], self.sid)
        self.assertEqual(answer["message"], f"Діагностику надіслано, номер {self.sid}")
        [event] = self.events("agent.diagnostics", self.sid)
        self.assertEqual((event.shift, event.user), (shift, self.cashier))
        self.assertEqual(event.data["page"]["last_error"]["message"], "Штрихкод 1 не знайдено")
        self.assertEqual(event.data["page"]["manager_password"], "••••")
        self.assertEqual(event.data["page"]["manager_pin"], "••••")
        # «завжди»: without a session of the page the server gives a number of its own
        answer = w.send_diagnostics(self.register.name)
        self.assertEqual(len(answer["session_id"]), 36)
        self.assertTrue(self.events("agent.diagnostics", answer["session_id"]))

    def test_logout_event(self):
        self.open()
        self.assertEqual(w.logout(self.register.name, self.sid), {"ok": True})
        [event] = self.events("kiosk.logout", self.sid)
        self.assertEqual((event.user, event.level), (self.cashier, "info"))
        self.assertTrue(event.shift)
        # a register of another cashier is not written into the event
        frappe.set_user("Administrator")
        other = make_pos_register()
        frappe.set_user(self.cashier)
        w.logout(other.name, "other-" + self.sid[:30])
        self.assertFalse(frappe.db.exists("POS Event Log", {"session_id": "other-" + self.sid[:30], "pos_register": other.name}))

    def test_page_commands_script(self):
        """The commands live in pos_commands.js, included into the page; «Вийти» is refused while paying."""
        page = frappe.get_doc("Page", "pos-workplace")
        page.load_assets()
        self.assertIn("beeone_app.POSCommands = class", page.script)
        source = (Path(w.__file__).parent / "pos_commands.js").read_text()
        for method in ("open_shift", "x_report", "close_shift", "cash_movement", "find_sale", "make_return",
                       "receipt_copy", "open_drawer", "send_diagnostics", "logout"):
            self.assertIn(f'api("{method}"', source)
        self.assertIn("hf-pos-paydialog", source)
