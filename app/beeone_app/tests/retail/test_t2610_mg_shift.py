# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2610 (F-306): «Відкрити зміну», X-звіт і Z-звіт на касі з «Апаратний РРО MG» двофазно через програму каси.

Single source of truth: docs/роздріб/фіскальні-пристрої.md («Провайдер „Апаратний РРО MG“», «Серверний контракт MG
prepare/accept (ROZ-307)»: the server returns the ClientTask, the page runs it in the cash program, the server writes
only after the confirmation, a repeated confirmation is idempotent), docs/роздріб/журнал-дій-каси.md («Події»).
"""

import copy
from uuid import uuid4

import frappe
from frappe.beeone.providers.fiscal import FiscalError

from beeone_app.company.settings import clear_settings_cache
from beeone_app.retail import shift_service
from beeone_app.retail.fiscal.registry import reset_emulators
from beeone_app.retail.page.pos_workplace import pos_workplace as w
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_user
from beeone_app.tests.factories.retail import (
    make_fiscal_device_setting,
    make_fiscalized_pos_receipt,
    make_pos_register,
    make_pos_shift,
)
from beeone_app.tests.retail import test_roz_308_pos_agent_program as roz308

SHIFT = "POS Shift"
PAPER = "Немає паперу в апараті: вставте папір і повторіть"


def envelope(task, body=None, **extra):
    """The answer of the cash program for a shift task (agent/core/core.go `Fiscal`)."""
    return {"task_id": task["task_id"], "checksum": task["checksum"], "fiscal_number": task["fiscal_number"],
            "operation": task["operation"], "http_status": 200, "ok": True,
            "body": {"FskMode": 1, "err": [], "currZ": 7} if body is None else body, **extra}


class TestT2610MGShift(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        frappe.db.set_single_value("BeeOne Settings", {"use_retail": 1, "use_multi_currency": 1})
        clear_settings_cache()
        reset_emulators()
        self.cashier = make_user(roles=["Касир"]).name
        self.register = make_pos_register(allow_negative_stock=1, cashiers=[{"user": self.cashier, "can_close_shift": 1}])
        self.setting = make_fiscal_device_setting(organization=self.register.organization, provider="mg_helpmicro",
                                                  device_operator=1, device_password="secret-2610")
        frappe.db.set_value("POS Register", self.register.name, "fiscal_device", self.setting.name)
        self.sid = str(uuid4())
        frappe.set_user(self.cashier)

    def tearDown(self):
        frappe.set_user("Administrator")
        super().tearDown()

    def shifts(self):
        return frappe.db.count(SHIFT, {"pos_register": self.register.name})

    def events(self, event):
        return frappe.get_all("POS Event Log", filters={"event": event, "pos_register": self.register.name},
                              fields=["level", "message", "data", "shift"], order_by="creation asc", ignore_permissions=True)

    def mg_shift(self):
        frappe.set_user("Administrator")
        shift = make_pos_shift(pos_register=self.register.name, cashier=self.cashier).name
        frappe.set_user(self.cashier)
        return shift

    # ------------------------------------------------------------ open

    def test_open_shift_is_a_task_then_confirmed_once(self):
        """AC1/AC2: no AttributeError; the shift exists only after the confirmation; a repeat gives the same shift."""
        result = w.open_shift(self.register.name, session_id=self.sid)
        task = result["task"]
        self.assertEqual((task["type"], task["provider"], task["operation"], task["method"], task["path"]),
                         ("client_task", "mg_helpmicro", "open_shift", "GET", "/cgi/state"))
        self.assertEqual((task["setting"], task["fiscal_number"]), (self.setting.name, self.setting.fiscal_number))
        self.assertNotIn("secret-2610", frappe.as_json(task))
        self.assertEqual(self.shifts(), 0)
        self.assertFalse(self.events("shift.open"))
        self.assertEqual(self.events("fiscal.request")[-1].data["operation"], "open_shift")

        answer = envelope(task)
        opened = w.confirm_open_shift(self.register.name, frappe.as_json(answer), session_id=self.sid)
        self.assertEqual(self.shifts(), 1)
        row = frappe.db.get_value(SHIFT, opened["name"], ["shift_state", "shift_id", "cashier", "fiscal_mode"], as_dict=True)
        self.assertEqual((row.shift_state, row.shift_id, row.cashier, row.fiscal_mode), ("open", "7", self.cashier, "online"))
        self.assertEqual(w.get_state(self.register.name)["shift"], opened["name"])

        again = w.confirm_open_shift(self.register.name, frappe.as_json(answer), session_id=self.sid)
        self.assertEqual((again["name"], again["repeated"]), (opened["name"], True))
        self.assertEqual(self.shifts(), 1)
        self.assertEqual(len(self.events("shift.open")), 1)
        self.assertEqual(len(self.events("fiscal.response")), 1)
        # another answer for the confirmed task is refused
        other = envelope(task, {"FskMode": 1, "err": [], "currZ": 8})
        self.assertRaises(FiscalError, w.confirm_open_shift, self.register.name, frappe.as_json(other))
        self.assertEqual(self.shifts(), 1)

    def test_open_shift_forged_or_refused(self):
        """Only the issued task, unchanged, from the same device; a refusal of the device creates nothing."""
        task = w.open_shift(self.register.name)["task"]
        forged = copy.deepcopy(task)
        forged["task_id"] = str(uuid4())
        for answer in (envelope(forged), {**envelope(task), "checksum": "0" * 64}, {**envelope(task), "fiscal_number": "1"},
                       {**envelope(task), "http_status": 500}, {**envelope(task), "task_id": "../x"}):
            self.assertRaisesRegex(FiscalError, "Некоректна відповідь апарата MG", w.confirm_open_shift, self.register.name,
                                   frappe.as_json(answer))
        self.assertRaisesRegex(FiscalError, PAPER, w.confirm_open_shift, self.register.name,
                               frappe.as_json(envelope(task, {"FskMode": 1, "err": [{"e": "x25"}]}, ok=False)))
        self.assertRaisesRegex(FiscalError, "не у фіскальному режимі", w.confirm_open_shift, self.register.name,
                               frappe.as_json(envelope(task, {"FskMode": 0, "err": []}, ok=False)))
        self.assertEqual(self.shifts(), 0)
        error = self.events("fiscal.error")[-1]
        self.assertEqual((error.level, error.data["operation"]), ("error", "open_shift"))
        # the task of another register is not accepted for this one
        frappe.set_user("Administrator")
        other = make_pos_register(cashiers=[{"user": self.cashier, "can_close_shift": 1}])
        frappe.db.set_value("POS Register", other.name, "fiscal_device", self.setting.name)
        frappe.set_user(self.cashier)
        self.assertRaises(FiscalError, w.confirm_open_shift, other.name, frappe.as_json(envelope(task)))
        # the same task still opens the shift of its register
        self.assertTrue(w.confirm_open_shift(self.register.name, frappe.as_json(envelope(task)))["name"])

    # ------------------------------------------------------------ X

    def test_x_report_written_after_confirmation(self):
        shift = self.mg_shift()
        frappe.set_user("Administrator")
        make_fiscalized_pos_receipt(shift=shift)
        frappe.set_user(self.cashier)
        task = w.x_report(shift, session_id=self.sid)["task"]
        self.assertEqual((task["operation"], task["path"], task["shift"]), ("x_report", "/cgi/proc/printreport?1", shift))
        self.assertEqual(frappe.db.get_value(SHIFT, shift, "receipts_count"), 0)
        self.assertFalse(self.events("shift.x_report"))
        answer = envelope(task, {}, z=7)
        x = w.confirm_x_report(shift, frappe.as_json(answer), session_id=self.sid)
        self.assertEqual((x["sell_cash"], x["receipts_count"], x["expected_cash"]), (100, 1, 100))
        row = frappe.db.get_value(SHIFT, shift, ["sell_cash", "receipts_count", "expected_cash", "shift_state"], as_dict=True)
        self.assertEqual((row.sell_cash, row.receipts_count, row.expected_cash, row.shift_state), (100, 1, 100, "open"))
        self.assertTrue(w.confirm_x_report(shift, frappe.as_json(answer), session_id=self.sid)["repeated"])
        self.assertEqual(len(self.events("shift.x_report")), 1)
        self.assertEqual(w.expected_cash(shift), {"expected_cash": 100})
        # the device refused: the message is kept, no snapshot
        task = w.x_report(shift)["task"]
        self.assertRaisesRegex(FiscalError, PAPER, w.confirm_x_report, shift,
                               frappe.as_json(envelope(task, {"err": [{"e": "x25"}]}, ok=False)))
        self.assertEqual(frappe.db.get_value(SHIFT, shift, "provider_message"), PAPER)

    # ------------------------------------------------------------ Z

    def test_close_shift_written_after_confirmation_once(self):
        shift = self.mg_shift()
        frappe.set_user("Administrator")
        make_fiscalized_pos_receipt(shift=shift)
        frappe.set_user(self.cashier)
        self.assertEqual(w.expected_cash(shift)["expected_cash"], 100)
        result = w.close_shift(shift, 90, session_id=self.sid)
        task = result["task"]
        self.assertEqual((task["operation"], task["path"], task["counted_cash"]), ("close_shift", "/cgi/proc/printreport?0", 90))
        row = frappe.db.get_value(SHIFT, shift, ["shift_state", "z_report_no", "closed_at"], as_dict=True)
        self.assertEqual((row.shift_state, row.z_report_no, row.closed_at), ("closing", None, None))
        self.assertFalse(self.events("shift.close"))
        reports = frappe.db.count("Retail Sales Report Doc")

        answer = envelope(task, {}, z=8)
        closed = w.confirm_close_shift(shift, frappe.as_json(answer), session_id=self.sid)
        self.assertEqual((closed["shift_state"], closed["z_report_no"], closed["cash_difference"]), ("closed", "7", -10))
        row = frappe.db.get_value(SHIFT, shift, ["shift_state", "z_report_no", "counted_cash", "sell_cash", "receipts_count"],
                                  as_dict=True)
        self.assertEqual((row.shift_state, row.z_report_no, row.counted_cash, row.sell_cash, row.receipts_count),
                         ("closed", "7", 90, 100, 1))
        self.assertEqual(frappe.db.count("Retail Sales Report Doc"), reports + 1)
        [event] = self.events("shift.close")
        self.assertEqual((event.data["counted_cash"], event.data["z_report_no"]), (90, "7"))

        again = w.confirm_close_shift(shift, frappe.as_json(answer), session_id=self.sid)
        self.assertEqual((again["z_report_no"], again["repeated"]), ("7", True))
        self.assertEqual(frappe.db.count("Retail Sales Report Doc"), reports + 1)
        self.assertEqual(len(self.events("shift.close")), 1)
        self.assertRaises(FiscalError, w.confirm_close_shift, shift, frappe.as_json(envelope(task, {}, z=9)))

    def test_close_refused_by_device_then_retried(self):
        shift = self.mg_shift()
        # a confirmation of a shift that is not closing is refused
        x = w.x_report(shift)["task"]
        self.assertRaisesRegex(frappe.ValidationError, "Зміна не закривається", w.confirm_close_shift, shift,
                               frappe.as_json(envelope(x, {})))
        self.assertEqual(frappe.db.get_value(SHIFT, shift, "shift_state"), "open")
        task = w.close_shift(shift, 0)["task"]
        self.assertRaisesRegex(FiscalError, PAPER, w.confirm_close_shift, shift,
                               frappe.as_json(envelope(task, {"err": [{"e": "x25"}]}, ok=False)))
        row = frappe.db.get_value(SHIFT, shift, ["shift_state", "provider_message", "z_report_no"], as_dict=True)
        self.assertEqual((row.shift_state, row.provider_message, row.z_report_no), ("close_error", PAPER, None))
        # «Повторити закриття»: a new task, the old one is not accepted any more
        retry = w.close_shift(shift, 0)["task"]
        self.assertNotEqual(retry["task_id"], task["task_id"])
        self.assertRaises(FiscalError, w.confirm_close_shift, shift, frappe.as_json(envelope(task, {}, z=2)))
        self.assertEqual(w.confirm_close_shift(shift, frappe.as_json(envelope(retry, {}, z=2)))["shift_state"], "closed")

    # ------------------------------------------------------------ other providers

    def test_other_providers_as_before(self):
        """AC3: a register with the emulator (the cloud providers) gets the result at once, no task, no confirmation."""
        frappe.set_user("Administrator")
        register = make_pos_register(cashiers=[{"user": self.cashier, "can_close_shift": 1}])
        frappe.set_user(self.cashier)
        opened = w.open_shift(register.name)
        self.assertNotIn("task", opened)
        self.assertEqual(frappe.db.get_value(SHIFT, opened["name"], "shift_state"), "open")
        x = w.x_report(opened["name"])
        self.assertNotIn("task", x)
        self.assertIn("expected_cash", x)
        closed = w.close_shift(opened["name"], w.expected_cash(opened["name"])["expected_cash"])
        self.assertEqual(closed["shift_state"], "closed")
        self.assertNotIn("task", closed)
        self.assertTrue(closed["z_report_no"])
        self.assertTrue(shift_service.open_shift)  # the module keeps its public commands

    def test_page_runs_the_task(self):
        """The page sends the task to `beeone_app.pos_agent.run` and the envelope to confirm_* of the server."""
        from pathlib import Path

        page = Path(frappe.get_app_path("beeone_app", "retail", "page", "pos_workplace"))
        js = (page / "pos_commands.js").read_text()
        for method in ("confirm_open_shift", "confirm_x_report", "confirm_close_shift"):
            self.assertIn(f'"{method}"', js)
            self.assertIn(f'"{method}"', (page / "pos_workplace.js").read_text())
        self.assertIn("agent.run(res.task)", js)


class TestT2610MGShiftOnEmulator(roz308.TestRoz308PosAgentProgram):
    """AC1 on the MG emulator (agent/emulator) through the cash program (the Go agent of ROZ-308) and the server."""

    def as_cashier(self, fn, *args):
        frappe.set_user(self.cashier)
        try:
            return fn(*args)
        finally:
            frappe.set_user("Administrator")

    def test_shift_x_z_through_program(self):
        setting = self.ready_device()
        self.assertEqual(setting.provider, "mg_helpmicro")
        register = self.register.name
        task = self.as_cashier(w.open_shift, register)["task"]
        opened = self.ok("/v1/fiscal/open_shift", {"task": task})
        self.assertTrue(opened["ok"], opened)
        shift = self.as_cashier(w.confirm_open_shift, register, frappe.as_json(opened))["name"]
        self.assertEqual(frappe.db.get_value(SHIFT, shift, ["shift_state", "shift_id"]), ("open", "1"))

        task = self.as_cashier(w.x_report, shift)["task"]
        printed = self.ok("/v1/fiscal/x_report", {"task": task})
        self.assertTrue(printed["ok"], printed)
        x = self.as_cashier(w.confirm_x_report, shift, frappe.as_json(printed))
        self.assertEqual(x["expected_cash"], 0)

        task = self.as_cashier(w.close_shift, shift, 0)["task"]
        z = self.ok("/v1/fiscal/close_shift", {"task": task})
        self.assertTrue(z["ok"], z)
        closed = self.as_cashier(w.confirm_close_shift, shift, frappe.as_json(z))
        self.assertEqual((closed["shift_state"], closed["z_report_no"]), ("closed", "1"))
        # the program answers a repeated task from its cache; the server does not write it twice
        again = self.ok("/v1/fiscal/close_shift", {"task": task})
        self.assertTrue(self.as_cashier(w.confirm_close_shift, shift, frappe.as_json(again))["repeated"])
        self.assertEqual(self.emu_get("stats")["reports"], [1, 0])
        self.assertEqual(frappe.db.count(SHIFT, {"pos_register": register}), 1)


# only the test of this task on the emulator: the inherited ROZ-308 tests run in their own file
for _name in dir(TestT2610MGShiftOnEmulator):
    if _name.startswith("test_") and _name != "test_shift_x_z_through_program":
        setattr(TestT2610MGShiftOnEmulator, _name, None)
