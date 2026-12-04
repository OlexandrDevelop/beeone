# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2613: «Внесення», «Видача» і «Повернення» на касі з «Апаратний РРО MG» двофазно через програму каси (F-310);
Z-звіт проти чеків з урахуванням повернених чеків (F-312).

Single source of truth: docs/роздріб/фіскальні-пристрої.md («Провайдер „Апаратний РРО MG“», «Серверний контракт MG
prepare/accept (ROZ-307)»: the server returns the ClientTask, the page runs it in the cash program, the server writes
only after the confirmation, a repeated confirmation is idempotent), docs/роздріб/зміна.md («Продано готівкою …
Кількість повернень», Перевірки: Z against the receipts and the returns of the shift), docs/роздріб/журнал-дій-каси.md.
"""

import copy
import time
from uuid import uuid4

import frappe
from frappe.beeone.providers.fiscal import FiscalError

from beeone_app.company.settings import clear_settings_cache
from beeone_app.retail import shift_service
from beeone_app.retail.fiscal.registry import reset_emulators, resolve_device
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
from beeone_app.tests.retail import test_roz_308_pos_agent_program as roz308

MOVEMENT, RETURN, RECEIPT, SHIFT = "POS Cash Movement", "POS Return", "POS Receipt", "POS Shift"
PAPER = "Немає паперу в апараті: вставте папір і повторіть"
INVALID = "Некоректна відповідь апарата MG"
TAX = [{"Id": 1, "Prc": 20}, {"Id": 2, "Prc": 7}, {"Id": 3, "Prc": 0}]
PAY = [{"id": 1, "Name": "Готівка", "Param": 0}, {"id": 2, "Name": "Картка", "Param": 1}]


def envelope(task, body, **extra):
    """The answer of the cash program for a task (agent/core/core.go `Fiscal`)."""
    return {"task_id": task["task_id"], "checksum": task["checksum"], "fiscal_number": task["fiscal_number"],
            "operation": task["operation"], "http_status": 200, "ok": True, "body": body, **extra}


def io_answer(task, di=77, total=None):
    """The tape object of the device for the service receipt of the task."""
    total = task["body"]["IO"][0]["IO"]["sum"] if total is None else total
    return envelope(task, {"IO": [{"IO": {"sum": total}}], "no": 3, "DI": di, "datetime": int(time.time())},
                    Tax=TAX, Pay=PAY)


def refund_answer(task, di=501):
    """The tape object of the device for the refund receipt of the task (S rows come back with their sums)."""
    rows = []
    for row in task["body"]["R"]:
        [(kind, value)] = row.items()
        rows.append({kind: {**value, "sum": round(value["qty"] * value["price"], 2)} if kind == "S" else value})
    return envelope(task, {"R": rows, "no": 12, "DI": di, "datetime": int(time.time())}, Tax=task["Tax"], Pay=task["Pay"])


def refused(task, kind):
    return envelope(task, {kind: [], "err": [{"e": "x25"}]}, ok=False)


class TestT2613MGCashAndReturn(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        frappe.db.set_single_value("BeeOne Settings", {"use_retail": 1, "use_multi_currency": 1})
        clear_settings_cache()
        reset_emulators()
        self.cashier = make_user(roles=["Касир"]).name
        self.register = make_pos_register(allow_negative_stock=1, cashiers=[
            {"user": self.cashier, "can_close_shift": 1, "can_refund": 1}])
        self.setting = make_fiscal_device_setting(organization=self.register.organization, provider="mg_helpmicro",
                                                  device_operator=1, device_password="secret-2613")
        frappe.db.set_value("POS Register", self.register.name, "fiscal_device", self.setting.name)
        post_cash_balance(self.register.organization, "cash", self.register.cash_box, self.register.currency, 1000,
                          date="2026-01-01")
        self.shift = make_pos_shift(pos_register=self.register.name, cashier=self.cashier).name
        self.sid = str(uuid4())
        frappe.set_user(self.cashier)

    def tearDown(self):
        frappe.set_user("Administrator")
        super().tearDown()

    def events(self, event):
        return frappe.get_all("POS Event Log", filters={"event": event, "pos_register": self.register.name},
                              fields=["level", "message", "data", "shift", "document", "session_id"],
                              order_by="creation asc", ignore_permissions=True)

    def sale(self):
        """A posted fiscalized receipt of 100 in cash in the MG shift, its item with a numeric code (MG)."""
        frappe.set_user("Administrator")
        doc = make_fiscalized_pos_receipt(shift=self.shift)
        frappe.db.set_value("Item", doc.inventory[0].item, "item_code", str(int(doc.receipt_uid.replace("-", "")[:10], 16)))
        frappe.set_user(self.cashier)
        return doc

    # ------------------------------------------------------------ service cash in / out

    def test_cash_in_out_written_after_confirmation_once(self):
        """AC1: a task instead of AttributeError; the document only after the confirmation; a repeat adds nothing."""
        for kind, amount, event in (("service_in", 500, "shift.cash_in"), ("service_out", 200, "shift.cash_out")):
            result = w.cash_movement(self.register.name, kind, amount, "розмін", session_id=self.sid)
            task = result["task"]
            self.assertEqual((task["type"], task["operation"], task["path"], task["shift"], task["amount"]),
                             ("client_task", kind, "/cgi/chk", self.shift, amount))
            self.assertEqual(task["body"], {"IO": [{"IO": {"sum": amount if kind == "service_in" else -amount}}]})
            self.assertNotIn("secret-2613", frappe.as_json(task))
            self.assertEqual(frappe.db.count(MOVEMENT, {"operation_kind": kind, "pos_register": self.register.name}), 0)
            self.assertFalse(self.events(event))
            self.assertEqual(self.events("fiscal.request")[-1].data["operation"], kind)

            answer = io_answer(task, di=70 + amount)
            done = w.confirm_cash_movement(self.register.name, frappe.as_json(answer), session_id=self.sid)
            row = frappe.db.get_value(MOVEMENT, done["name"], ["docstatus", "receipt_status", "operation_kind", "shift",
                                                               "amount", "purpose", "fiscal_code"], as_dict=True)
            self.assertEqual((row.docstatus, row.receipt_status, row.operation_kind, row.shift, row.amount, row.purpose,
                              row.fiscal_code), (1, "fiscalized", kind, self.shift, amount, "розмін", str(70 + amount)))
            again = w.confirm_cash_movement(self.register.name, frappe.as_json(answer), session_id=self.sid)
            self.assertEqual((again["name"], again["repeated"]), (done["name"], True))
            self.assertEqual(frappe.db.count(MOVEMENT, {"operation_kind": kind, "pos_register": self.register.name}), 1)
            [logged] = self.events(event)
            self.assertEqual((logged.document, logged.session_id, logged.data["amount"]), (done["name"], self.sid, amount))
            # another answer for the confirmed task is refused
            self.assertRaises(FiscalError, w.confirm_cash_movement, self.register.name,
                              frappe.as_json(io_answer(task, di=999)))
        x = shift_service._document_totals(self.shift)
        self.assertEqual((x["service_in"], x["service_out"]), (500, 200))

    def test_cash_movement_refused_or_forged(self):
        """A refusal of the device or a foreign / changed answer writes no document."""
        task = w.cash_movement(self.register.name, "service_in", 300, session_id=self.sid)["task"]
        self.assertRaisesRegex(FiscalError, PAPER, w.confirm_cash_movement, self.register.name,
                               frappe.as_json(refused(task, "IO")), session_id=self.sid)
        self.assertEqual(self.events("fiscal.error")[-1].data["operation"], "service_in")
        forged = copy.deepcopy(task)
        forged["task_id"] = str(uuid4())
        for answer in (io_answer(forged), io_answer(task, total=3000), io_answer(task, di=0),
                       {**io_answer(task), "checksum": "0" * 64}, {**io_answer(task), "operation": "service_out"},
                       {**io_answer(task), "fiscal_number": "1"}):
            self.assertRaisesRegex(FiscalError, INVALID, w.confirm_cash_movement, self.register.name, frappe.as_json(answer))
        self.assertEqual(frappe.db.count(MOVEMENT, {"pos_register": self.register.name}), 0)
        # the issued task still confirms
        self.assertTrue(w.confirm_cash_movement(self.register.name, frappe.as_json(io_answer(task)))["name"])

    # ------------------------------------------------------------ return

    def test_return_written_after_confirmation_once(self):
        """AC1: the refund is a task with the tables of the device; the return only after the confirmation, once."""
        sale = self.sale()
        self.assertRaisesRegex(frappe.ValidationError, "Передайте таблиці Tax і Pay", w.make_return, self.register.name,
                               sale.name, [{"idx": 1, "qty": sale.inventory[0].qty}], "брак")
        rows = [{"idx": 1, "qty": sale.inventory[0].qty}]
        result = w.make_return(self.register.name, sale.name, rows, "брак", session_id=self.sid, tax=frappe.as_json(TAX),
                               pay_table=frappe.as_json(PAY))
        task = result["task"]
        self.assertEqual((task["operation"], task["path"], task["receipt"], task["total"], task["rows"]),
                         ("refund", "/cgi/chk", sale.name, 10000, rows))
        self.assertEqual(next(iter(task["body"])), "R")
        self.assertEqual(frappe.db.count(RETURN, {"receipt": sale.name}), 0)
        self.assertFalse(self.events("refund.confirm"))

        answer = refund_answer(task)
        done = w.confirm_return(self.register.name, frappe.as_json(answer), session_id=self.sid)
        self.assertEqual((done["fiscal_code"], done["amount"]), ("501", 100))
        ret = frappe.db.get_value(RETURN, done["name"], ["docstatus", "receipt_status", "receipt", "shift", "receipt_uid",
                                                         "document_amount", "reason"], as_dict=True)
        self.assertEqual((ret.docstatus, ret.receipt_status, ret.receipt, ret.shift, ret.receipt_uid, ret.document_amount,
                          ret.reason), (1, "fiscalized", sale.name, self.shift, task["receipt_uid"], 100, "брак"))
        self.assertEqual(frappe.db.get_value(RECEIPT, sale.name, "receipt_status"), "returned")
        again = w.confirm_return(self.register.name, frappe.as_json(answer), session_id=self.sid)
        self.assertEqual((again["name"], again["repeated"]), (done["name"], True))
        self.assertEqual(frappe.db.count(RETURN, {"receipt": sale.name}), 1)
        [logged] = self.events("refund.confirm")
        self.assertEqual((logged.document, logged.session_id, logged.data["rows"], logged.data["manager_override"]),
                         (done["name"], self.sid, rows, False))
        self.assertEqual(len(self.events("fiscal.response")), 1)
        self.assertRaises(FiscalError, w.confirm_return, self.register.name, frappe.as_json(refund_answer(task, di=502)))

    def test_return_refused_or_forged(self):
        sale = self.sale()
        rows = [{"idx": 1, "qty": sale.inventory[0].qty}]
        task = w.make_return(self.register.name, sale.name, rows, "брак", tax=TAX, pay_table=PAY)["task"]
        self.assertRaisesRegex(FiscalError, PAPER, w.confirm_return, self.register.name, frappe.as_json(refused(task, "R")))
        good = refund_answer(task)
        changed = copy.deepcopy(good)
        changed["body"]["R"] = [r for r in changed["body"]["R"] if "P" not in r]
        for answer in (changed, {**good, "Tax": []}, {**good, "checksum": "0" * 64}, {**good, "task_id": str(uuid4())}):
            self.assertRaises(FiscalError, w.confirm_return, self.register.name, frappe.as_json(answer))
        self.assertEqual(frappe.db.count(RETURN, {"receipt": sale.name}), 0)
        self.assertEqual(frappe.db.get_value(RECEIPT, sale.name, "receipt_status"), "fiscalized")
        self.assertTrue(w.confirm_return(self.register.name, frappe.as_json(good))["name"])

    # ------------------------------------------------------------ F-312: Z against the receipts

    def test_returned_receipt_gives_no_z_difference(self):
        """AC2: a receipt returned in full in the same shift: Z and the documents agree, no «Розбіжність»."""
        sale = self.sale()
        task = w.make_return(self.register.name, sale.name, [{"idx": 1, "qty": sale.inventory[0].qty}], "брак",
                             tax=TAX, pay_table=PAY)["task"]
        w.confirm_return(self.register.name, frappe.as_json(refund_answer(task)))
        self.assertEqual(frappe.db.get_value(RECEIPT, sale.name, "receipt_status"), "returned")
        task = w.close_shift(self.shift, 0)["task"]
        frappe.message_log = []
        closed = w.confirm_close_shift(self.shift, frappe.as_json(envelope(task, {}, z=3)))
        self.assertEqual(closed["z_difference"], {"cash": 0, "card": 0})
        self.assertFalse([m for m in frappe.message_log if "Розбіжність між Z-звітом" in str(m)])
        row = frappe.db.get_value(SHIFT, self.shift, ["sell_cash", "return_cash"], as_dict=True)
        self.assertEqual((row.sell_cash, row.return_cash), (100, 100))

    def test_z_difference_counts_returned_receipts_for_every_provider(self):
        """AC2/AC4: the comparison itself, whatever provider gave the Z totals."""
        sale = self.sale()
        frappe.db.set_value(RECEIPT, sale.name, "receipt_status", "returned", update_modified=False)
        doc = frappe.get_doc(SHIFT, self.shift)
        doc.sell_cash, doc.return_cash = 100, 0
        self.assertEqual(shift_service._z_difference(doc), {"cash": 0, "card": 0})
        doc.sell_cash = 130
        self.assertEqual(shift_service._z_difference(doc), {"cash": 30, "card": 0})

    # ------------------------------------------------------------ other providers, the page

    def test_other_providers_as_before(self):
        """AC4: the emulator (as the cloud providers) answers at once: no task, the document is posted."""
        frappe.set_user("Administrator")
        register = make_pos_register(cashiers=[{"user": self.cashier, "can_close_shift": 1, "can_refund": 1}])
        post_cash_balance(register.organization, "cash", register.cash_box, register.currency, 1000, date="2026-01-01")
        frappe.set_user(self.cashier)
        shift = w.open_shift(register.name)["name"]
        frappe.set_user("Administrator")
        sale = make_fiscalized_pos_receipt(shift=shift, posting_date=frappe.utils.nowdate(), posting_time=frappe.utils.nowtime())
        frappe.set_user(self.cashier)
        moved = w.cash_movement(register.name, "service_in", 100)
        self.assertNotIn("task", moved)
        self.assertEqual(frappe.db.get_value(MOVEMENT, moved["name"], ["docstatus", "receipt_status"]), (1, "fiscalized"))
        done = w.make_return(register.name, sale.name, [{"idx": 1, "qty": sale.inventory[0].qty}], "брак")
        self.assertNotIn("task", done)
        self.assertEqual(frappe.db.get_value(RETURN, done["name"], ["docstatus", "receipt_status"]), (1, "fiscalized"))
        self.assertEqual(frappe.db.get_value(RECEIPT, sale.name, "receipt_status"), "returned")

    def test_page_runs_the_tasks(self):
        from pathlib import Path

        page = Path(frappe.get_app_path("beeone_app", "retail", "page", "pos_workplace"))
        js = (page / "pos_commands.js").read_text()
        for method in ("confirm_cash_movement", "confirm_return"):
            self.assertIn(f'"{method}"', js)
            self.assertIn(f'"{method}"', (page / "pos_workplace.js").read_text())
        self.assertIn("agent.tables()", js)


class TestT2613MGOnEmulator(roz308.TestRoz308PosAgentProgram):
    """AC1 on the MG emulator (agent/emulator) through the cash program (the Go agent of ROZ-308) and the server."""

    def as_cashier(self, fn, *args, **kwargs):
        frappe.set_user(self.cashier)
        try:
            return fn(*args, **kwargs)
        finally:
            frappe.set_user("Administrator")

    def test_cash_and_return_through_program(self):
        self.ready_device()
        frappe.db.set_value("POS Register Cashier", {"parent": self.register.name, "user": self.cashier}, "can_refund", 1)
        post_cash_balance(self.register.organization, "cash", self.register.cash_box, self.register.currency, 1000,
                          date="2026-01-01")
        register = self.register.name
        shift, doc = self.receipt()
        setting = frappe.db.get_value("POS Register", register, "fiscal_device")
        opened = self.ok("/v1/fiscal/open_shift", {"task": resolve_device(setting).open_shift().as_dict()})
        self.assertTrue(opened["ok"], opened)
        sold = self.ok("/v1/fiscal/sell", {"task": self.prepare(doc)})
        self.assertTrue(sold["ok"], sold)
        self.accept(doc, sold)

        for kind, amount in (("service_in", 200), ("service_out", 50)):
            task = self.as_cashier(w.cash_movement, register, kind, amount)["task"]
            printed = self.ok(f"/v1/fiscal/{kind}", {"task": task})
            self.assertTrue(printed["ok"], printed)
            done = self.as_cashier(w.confirm_cash_movement, register, frappe.as_json(printed))
            self.assertEqual(frappe.db.get_value(MOVEMENT, done["name"], ["docstatus", "fiscal_code"]), (1, str(printed["DI"])))
            # the program answers a repeated task from its cache; the server does not write it twice
            again = self.ok(f"/v1/fiscal/{kind}", {"task": task})
            self.assertTrue(self.as_cashier(w.confirm_cash_movement, register, frappe.as_json(again))["repeated"])
        self.assertEqual(frappe.db.count(MOVEMENT, {"pos_register": register, "docstatus": 1}), 2)

        tables = self.ok("/v1/fiscal/tables")
        doc.reload()
        task = self.as_cashier(w.make_return, register, doc.name, [{"idx": 1, "qty": doc.inventory[0].qty}], "брак",
                               tax=tables["Tax"], pay_table=tables["Pay"])["task"]
        printed = self.ok("/v1/fiscal/refund", {"task": task})
        self.assertTrue(printed["ok"], printed)
        done = self.as_cashier(w.confirm_return, register, frappe.as_json(printed))
        self.assertEqual(frappe.db.get_value(RETURN, done["name"], ["docstatus", "fiscal_code"]), (1, str(printed["DI"])))
        again = self.ok("/v1/fiscal/refund", {"task": task})
        self.assertTrue(self.as_cashier(w.confirm_return, register, frappe.as_json(again))["repeated"])
        self.assertEqual(frappe.db.count(RETURN, {"receipt": doc.name, "docstatus": 1}), 1)
        tape = self.emu_get("tape")
        self.assertEqual([next(k for k in ("F", "R", "IO") if k in obj) for obj in tape][-4:], ["F", "IO", "IO", "R"])


# only the test of this task on the emulator: the inherited ROZ-308 tests run in their own file
for _name in dir(TestT2613MGOnEmulator):
    if _name.startswith("test_") and _name != "test_cash_and_return_through_program":
        setattr(TestT2613MGOnEmulator, _name, None)
