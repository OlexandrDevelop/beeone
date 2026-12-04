# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""ROZ-304: the payment of the cashier workplace — cash with change, cash + card, the checks of «Пробити», postponed
and cancelled receipts, a retry with the same `receipt_uid`, the task of «Апаратний РРО MG» and the events.

Single source of truth: docs/роздріб/робоче-місце-касира.md («Оплата (діалог)», «Команди», «Кроки алгоритму»,
«Поведінка при помилці»), docs/роздріб/фіскальні-пристрої.md (MG), docs/роздріб/журнал-дій-каси.md.
"""

import copy
from datetime import date, timedelta

import frappe
from frappe.beeone.registers.posting import Moment

from beeone_app.company.settings import clear_settings_cache
from beeone_app.retail.fiscal.registry import reset_emulators, resolve_device
from beeone_app.retail.page.pos_workplace import pos_workplace as w
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_user
from beeone_app.tests.factories.inventory import put_bin_stock, put_stock
from beeone_app.tests.factories.money import make_acquiring_terminal
from beeone_app.tests.factories.pricing import make_item_price
from beeone_app.tests.factories.products import make_item, make_vat_rate
from beeone_app.tests.factories.retail import make_fiscal_device_setting, make_pos_register, make_pos_shift

TAX = [{"Id": 3, "Prc": 20, "Extra": 0}, {"Id": 5, "Prc": 0, "Extra": 0}]
PAY = [{"id": 1, "Name": "Готівка", "Param": 35}, {"id": 4, "Name": "Картка", "Param": 17}]


class TestRoz304RmkPayment(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        frappe.db.set_single_value("BeeOne Settings", {"use_retail": 1, "use_multi_currency": 1, "allow_negative_stock": 0})
        clear_settings_cache()
        reset_emulators()
        self.assertEqual(frappe.db.db_type, "postgres")
        self.cashier = make_user(roles=["Касир"]).name
        self.register = make_pos_register(cashiers=[{"user": self.cashier, "can_close_shift": 1}])
        terminal = make_acquiring_terminal(organization=self.register.organization)
        frappe.db.set_value("POS Register", self.register.name, "acquiring_contract", terminal.name)
        no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or make_vat_rate(vat_kind="not_object", rate=0).name
        self.item = make_item(vat_rate=no_vat)
        # a numeric code: MG prints it as the code of the row
        frappe.db.set_value("Item", self.item.name, "item_code", str(int(frappe.generate_hash(length=10), 16))[:12])
        self.item.reload()
        make_item_price(price_type=self.register.price_type, item=self.item.name, uom=self.item.stock_uom, price=87.40)
        early = Moment(date(2026, 1, 1), timedelta(0), frappe.utils.now_datetime(), "pos304")
        put_stock(self.register.organization, self.register.warehouse, self.item.name, 50, amount=500, moment=early)
        put_bin_stock(self.register.organization, self.register.warehouse, self.item.name, 50, moment=early)
        frappe.set_user(self.cashier)

    def tearDown(self):
        frappe.set_user("Administrator")
        super().tearDown()

    def basket(self, qty=1):
        """An open shift and a receipt of 87,40 × qty."""
        w.open_shift(self.register.name)
        return w.add_item(self.register.name, self.item.name, qty)["receipt"]

    def receipt(self, name):
        return frappe.get_doc("POS Receipt", name)

    def assert_refused(self, pattern, receipt, **payment):
        with self.assertRaisesRegex(frappe.ValidationError, pattern):
            w.pay(receipt["name"], **payment)
        frappe.clear_messages()
        doc = self.receipt(receipt["name"])
        self.assertEqual((doc.docstatus, doc.receipt_status, doc.fiscal_code), (0, "draft", None))

    def test_cash_payment_change(self):
        receipt = self.basket()
        self.assertEqual(receipt["total"], 87.40)
        paid = w.pay(receipt["name"], cash=87.40, card=0, cash_received=100)
        self.assertEqual((paid["status"], paid["change"], paid["receipt"]), ("fiscalized", 12.60, None))
        self.assertTrue(paid["fiscal_code"].startswith("EMU-"))
        doc = self.receipt(receipt["name"])
        self.assertEqual((doc.docstatus, doc.receipt_status, doc.cash_received, doc.change), (1, "fiscalized", 100, 12.60))
        self.assertEqual([(p.payment_kind, p.amount) for p in doc.payments], [("cash", 87.40)])
        self.assertIsNone(w.get_state(self.register.name)["receipt"])

    def test_mixed_payment(self):
        receipt = self.basket()
        paid = w.pay(receipt["name"], cash=50, card=37.40, cash_received=50, auth_code="A304", rrn="RRN304",
                     card_mask="************1234")
        self.assertEqual((paid["status"], paid["change"]), ("fiscalized", 0))
        doc = self.receipt(receipt["name"])
        self.assertEqual(doc.docstatus, 1)
        rows = {p.payment_kind: p for p in doc.payments}
        self.assertEqual((rows["cash"].amount, rows["card"].amount), (50, 37.40))
        self.assertEqual((rows["card"].auth_code, rows["card"].rrn, rows["card"].card_mask), ("A304", "RRN304", "************1234"))
        self.assertTrue(doc.acquiring_contract)

    def test_card_over_rest_refused(self):
        receipt = self.basket()
        self.assert_refused("перевищує залишок до оплати 37.40", receipt, cash=50, card=50, cash_received=50,
                            auth_code="A304", rrn="RRN304")
        self.assert_refused("перевищує залишок до оплати 87.40", receipt, cash=0, card=90, auth_code="A304", rrn="RRN304")
        # a card payment needs the authorization code and the RRN of the terminal
        self.assert_refused("Вкажіть код авторизації та RRN", receipt, cash=0, card=87.40)

    def test_sum_mismatch_refused(self):
        receipt = self.basket()
        self.assert_refused("Сума оплат 50.00 не дорівнює сумі чека 87.40", receipt, cash=50, card=0, cash_received=100)
        self.assert_refused("Сума оплат 100.00 не дорівнює сумі чека 87.40", receipt, cash=100, card=0, cash_received=100)

    def test_shift_closed_refused(self):
        receipt = self.basket()
        frappe.set_user("Administrator")
        shift = frappe.db.get_value("POS Receipt", receipt["name"], "shift")
        frappe.db.set_value("POS Shift", shift, "shift_state", "closed")
        frappe.set_user(self.cashier)
        # the message of the workplace: «Спершу відкрийте зміну»
        self.assert_refused("відкрийте зміну", receipt, cash=87.40, card=0)

    def test_hold_and_resume(self):
        first = self.basket(qty=2)
        w.postpone(first["name"])
        state = w.get_state(self.register.name)
        self.assertIsNone(state["receipt"])
        self.assertEqual([p["name"] for p in state["postponed"]], [first["name"]])
        second = w.add_item(self.register.name, self.item.name, 1)["receipt"]
        self.assertNotEqual(second["name"], first["name"])
        resumed = w.resume(first["name"])["receipt"]
        self.assertEqual(resumed["name"], first["name"])
        self.assertEqual([(r["item"], r["qty"]) for r in resumed["rows"]], [(self.item.name, 2)])
        self.assertEqual(resumed["total"], first["total"])
        self.assertEqual(w.get_state(self.register.name)["receipt"]["name"], first["name"])

    def test_cancel_draft(self):
        from uuid import uuid4

        from beeone_app.retail import manager_pin

        receipt = self.basket()
        # a receipt with rows: the cashier cancels it only with the PIN of a manager (docs «Рішення: PIN керівника»)
        self.assertRaisesRegex(frappe.ValidationError, "лише з PIN керівника", w.cancel_receipt, receipt["name"])
        frappe.set_user("Administrator")
        pin = str(100000 + uuid4().int % 900000)
        manager_pin.set_manager_pin(pin, make_user(roles=["Керівник"]).name)
        frappe.set_user(self.cashier)
        w.cancel_receipt(receipt["name"], manager_pin=pin)
        self.assertEqual(frappe.db.get_value("POS Receipt", receipt["name"], ["receipt_status", "docstatus"]), ("cancelled", 0))
        self.assertIsNone(w.get_state(self.register.name)["receipt"])

    def test_provider_error_retry_same_uid(self):
        receipt = self.basket()
        uid = frappe.db.get_value("POS Receipt", receipt["name"], "receipt_uid")
        device = resolve_device(self.register.fiscal_device)
        device.mode = "error"
        failed = w.pay(receipt["name"], cash=87.40, card=0, cash_received=100)
        frappe.clear_messages()
        self.assertEqual(failed["status"], "fiscal_error")
        self.assertTrue(failed["message"])
        self.assertNotIn("Traceback", failed["message"])
        # the receipt stays in the basket for «Повторити»; its rows do not change
        state = w.get_state(self.register.name)
        self.assertEqual((state["receipt"]["name"], state["receipt"]["status"]), (receipt["name"], "fiscal_error"))
        self.assertRaisesRegex(frappe.ValidationError, "повторіть оплату", w.add_item, self.register.name, self.item.name, 1)
        frappe.clear_messages()
        device.mode = "ok"
        paid = w.pay(receipt["name"], cash=87.40, card=0, cash_received=100)
        self.assertEqual((paid["status"], paid["change"]), ("fiscalized", 12.60))
        doc = self.receipt(receipt["name"])
        self.assertEqual((doc.receipt_uid, doc.docstatus), (uid, 1))
        self.assertEqual(frappe.db.count("POS Receipt", {"receipt_uid": uid}), 1)
        # one fiscal number: the device made exactly one receipt
        self.assertEqual(device.seq, 1)
        self.assertEqual(frappe.db.count("POS Receipt", {"pos_register": self.register.name, "fiscal_code": ["is", "set"]}), 1)
        events = frappe.get_all("POS Event Log", filters={"document": doc.name}, pluck="event", order_by="creation asc")
        for event in ("fiscal.error", "fiscal.retry", "fiscal.response", "doc.post"):
            self.assertIn(event, events)
        self.assertLess(events.index("fiscal.error"), events.index("fiscal.retry"))

    def mg_register(self):
        frappe.set_user("Administrator")
        setting = make_fiscal_device_setting(organization=self.register.organization, provider="mg_helpmicro", device_operator=1)
        frappe.db.set_value("POS Register", self.register.name, "fiscal_device", setting.name)
        make_pos_shift(pos_register=self.register.name, cashier=self.cashier)
        frappe.set_user(self.cashier)
        return setting

    def mg_response(self, task, **body):
        return {
            "task_id": task["task_id"], "checksum": task["checksum"], "http_status": 200,
            "fiscal_number": task["fiscal_number"], "Tax": copy.deepcopy(task["Tax"]), "Pay": copy.deepcopy(task["Pay"]),
            "body": {**copy.deepcopy(task["body"]), "no": 304, "DI": 3040001, "datetime": 1795850000, **body},
        }

    def test_client_side_provider_task(self):
        self.mg_register()
        state = w.get_state(self.register.name)
        self.assertEqual(state["fiscal_provider"], "mg_helpmicro")
        receipt = w.add_item(self.register.name, self.item.name, 1)["receipt"]
        sent = w.pay(receipt["name"], cash=87.40, card=0, cash_received=100, tax=TAX, pay_table=PAY)
        # the receipt is not posted: the task goes to the cash program
        self.assertEqual(sent["status"], "awaiting_payment")
        task = sent["task"]
        self.assertEqual((task["provider"], task["operation"], task["path"]), ("mg_helpmicro", "sell", "/cgi/chk"))
        rows = task["body"]["F"]
        self.assertIn({"C": {"cm": f"HiveFirm: {receipt['name']}"}}, rows)
        self.assertEqual([r["S"]["price"] for r in rows if "S" in r], [87.40])
        self.assertEqual([r["P"]["sum"] for r in rows if "P" in r], [87.40])
        self.assertEqual(self.receipt(receipt["name"]).docstatus, 0)
        self.assertEqual(w.get_state(self.register.name)["receipt"]["name"], receipt["name"])
        # a retry before the result gets the same task (the program checks the last receipt of the device)
        again = w.pay(receipt["name"], cash=87.40, card=0, cash_received=100, tax=TAX, pay_table=PAY)
        self.assertEqual(again["task"]["task_id"], task["task_id"])
        self.assertRaisesRegex(frappe.ValidationError, "останній чек апарата", w.cancel_receipt, receipt["name"])
        frappe.clear_messages()
        response = self.mg_response(task)
        done = w.confirm_fiscal(receipt["name"], frappe.as_json(response))
        self.assertEqual((done["status"], done["fiscal_code"], done["change"], done["receipt"]), ("fiscalized", "3040001", 12.60, None))
        doc = self.receipt(receipt["name"])
        self.assertEqual((doc.docstatus, doc.fiscal_code, doc.cash_received), (1, "3040001", 100))
        # the same result once more posts nothing twice
        self.assertEqual(w.confirm_fiscal(receipt["name"], response)["fiscal_code"], "3040001")
        self.assertEqual(frappe.db.count("POS Receipt", {"fiscal_code": "3040001"}), 1)
        self.assertIsNone(w.get_state(self.register.name)["receipt"])
        events = frappe.get_all("POS Event Log", filters={"document": doc.name}, pluck="event")
        self.assertEqual(events.count("fiscal.request"), 1)
        self.assertEqual(events.count("doc.post"), 1)
        self.assertIn("fiscal.retry", events)

    def test_events_written(self):
        receipt = self.basket()
        w.pay(receipt["name"], cash=87.40, card=0, cash_received=100, session_id="s-304")
        rows = frappe.get_all(
            "POS Event Log", filters={"document": receipt["name"]},
            fields=["event", "source", "level", "session_id", "duration_ms", "data", "fiscal_device"], order_by="creation asc",
        )
        by_event = {r.event: r for r in rows}
        for event in ("pay.confirm", "fiscal.request", "fiscal.response", "doc.post"):
            self.assertIn(event, by_event)
            self.assertEqual((by_event[event].source, by_event[event].session_id), ("server", "s-304"))
        events = [r.event for r in rows]
        self.assertLess(events.index("pay.confirm"), events.index("fiscal.request"))
        self.assertLess(events.index("fiscal.request"), events.index("fiscal.response"))
        for event in ("pay.confirm", "fiscal.response"):
            self.assertGreaterEqual(by_event[event].duration_ms or 0, 1)
        confirm = frappe.parse_json(by_event["pay.confirm"].data)
        self.assertEqual((confirm["cash"], confirm["received"], confirm["change"]), (87.40, 100, 12.60))
        request = frappe.parse_json(by_event["fiscal.request"].data)
        self.assertEqual((request["total"], request["rows"], request["provider"]), (8740, 1, "emulator"))
        self.assertEqual(by_event["fiscal.request"].fiscal_device, self.register.fiscal_device)
        self.assertTrue(frappe.parse_json(by_event["fiscal.response"].data)["fiscal_code"].startswith("EMU-"))
        # an error of the provider: `fiscal.error` with the text shown to the cashier
        second = w.add_item(self.register.name, self.item.name, 1)["receipt"]
        resolve_device(self.register.fiscal_device).mode = "error"
        w.pay(second["name"], cash=87.40, card=0)
        frappe.clear_messages()
        error = frappe.get_all("POS Event Log", filters={"document": second["name"], "event": "fiscal.error"},
                               fields=["level", "message"])
        self.assertEqual(len(error), 1)
        self.assertEqual(error[0].level, "error")
        self.assertTrue(error[0].message)
