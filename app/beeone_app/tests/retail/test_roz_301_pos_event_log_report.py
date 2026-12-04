# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""ROZ-301: report «Журнал дій каси», session chronology, retention cleanup, alerts on repeated errors.

Source of truth: docs/роздріб/журнал-дій-каси.md («Перегляд», «Зберігання й продуктивність»).
"""

import frappe
from frappe.utils import add_days, now_datetime, nowdate

from beeone_app.retail import pos_log
from beeone_app.retail.report.pos_event_log_report import pos_event_log_report as report
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_beeone_settings, make_user
from beeone_app.tests.factories.retail import make_pos_register

DOCTYPE = "POS Event Log"


def _put(register, session="s-r", **values):
    row = {"event": "cart.add", "level": "info", "session_id": session, "seq": 1, "message": "рядок", "pos_register": register}
    row.update(values)
    pos_log.log_event(**{k: v for k, v in row.items() if k not in ("event",)}, event=row["event"])


class TestRoz301PosEventLogReport(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        # a register needs retail; its contract factory takes a foreign settlement currency
        make_beeone_settings(use_retail=1, use_multi_currency=1)
        self.cashier = make_user(roles=["Касир"]).name
        self.register = make_pos_register(cashiers=[{"user": self.cashier}]).name
        self.base = {"date_from": nowdate(), "date_to": nowdate(), "pos_register": self.register}

    def _rows(self, **filters):
        return report.execute({**self.base, **filters})[1]

    def test_filters_each(self):
        _put(self.register, event="scan.input", seq=1, message="штрихкод 482")
        _put(self.register, event="cart.add", seq=2, level="warning")
        _put(self.register, session="other", event="pay.confirm", seq=1)
        self.assertEqual(len(self._rows()), 3)
        self.assertEqual([r["event"] for r in self._rows(event="scan.input")], ["scan.input"])
        self.assertEqual(len(self._rows(level="warning")), 1)
        self.assertEqual(len(self._rows(session_id="other")), 1)
        self.assertEqual(len(self._rows(text="482")), 1)
        self.assertEqual(len(self._rows(source="server")), 3)
        self.assertEqual(self._rows(pos_register=make_pos_register().name), [])

    def test_session_order_and_gaps(self):
        for seq in (4, 1, 2):
            _put(self.register, seq=seq)
        rows = self._rows(session_id="s-r")
        self.assertEqual([r.get("seq") for r in rows], [1, 2, None, 4])
        self.assertEqual(rows[2]["message"], "Втрачено подій: 1")

    def test_errors_only(self):
        _put(self.register, level="error", event="fiscal.error")
        _put(self.register, seq=2)
        rows = self._rows(errors_only=1)
        self.assertEqual([r["event"] for r in rows], ["fiscal.error"])
        self.assertEqual(rows[0]["level"], "Помилка")

    def test_retention_default_and_cleanup(self):
        self.assertEqual(pos_log.retention_days(), 180)
        _put(self.register, session="old")
        _put(self.register, session="young")
        old, young = (frappe.get_all(DOCTYPE, filters={"session_id": s}, pluck="name")[0] for s in ("old", "young"))
        frappe.db.set_value(DOCTYPE, old, "server_time", f"{add_days(nowdate(), -181)} 10:00:00", update_modified=False)
        frappe.db.set_value(DOCTYPE, young, "server_time", f"{add_days(nowdate(), -179)} 10:00:00", update_modified=False)
        orig = frappe.db.commit
        frappe.db.commit = lambda *a, **k: None
        try:
            pos_log.cleanup()
        finally:
            frappe.db.commit = orig
        self.assertFalse(frappe.db.exists(DOCTYPE, old))
        self.assertTrue(frappe.db.exists(DOCTYPE, young))

    def test_alert_on_repeated_errors(self):
        admin = make_user(roles=["Адміністратор"]).name
        frappe.cache().delete_value(f"beeone_app:pos_log_alert:{self.register}")
        before = frappe.db.count("Notification Log", {"for_user": admin})
        _put(self.register, level="error", event="fiscal.error", message="Немає паперу")
        self.assertEqual(frappe.db.count("Notification Log", {"for_user": admin}), before)
        _put(self.register, level="error", event="fiscal.error", seq=2, message="Немає паперу")
        self.assertEqual(frappe.db.count("Notification Log", {"for_user": admin}), before + 1)
        _put(self.register, level="error", event="fiscal.error", seq=3)
        self.assertEqual(frappe.db.count("Notification Log", {"for_user": admin}), before + 1)
        frappe.cache().delete_value(f"beeone_app:pos_log_alert:{self.register}")

    def test_report_rights(self):
        roles = {r.role for r in frappe.get_doc("Report", "POS Event Log Report").roles}
        self.assertIn("Адміністратор", roles)
        self.assertIn("Керівник", roles)
        self.assertNotIn("Касир", roles)

    def test_desk_and_register_command(self):
        from beeone_app.retail import platform

        entries = platform.DESK.get("administration", [])
        self.assertTrue(any(isinstance(e, dict) and e.get("doctype") == "POS Event Log Report" for e in entries))
        self.assertIn({"cron": "30 2 * * *", "method": "beeone_app.retail.pos_log.cleanup"}, platform.SCHEDULED_JOBS)
