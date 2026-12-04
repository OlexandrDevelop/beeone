# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""ROZ-300: the journal of the cashier workplace — structure, reception of the events, masking.

Source of truth: docs/роздріб/журнал-дій-каси.md (Структура; Хто пише; Маскування; Права).
"""

import json

import frappe

from beeone_app.retail import enums, pos_log
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_user
from beeone_app.tests.factories.retail import make_pos_register

DOCTYPE = "POS Event Log"

FIELDS = {
    "server_time": ("Datetime", None),
    "client_time": ("Datetime", None),
    "seq": ("Int", None),
    "session_id": ("Data", 36),
    "source": ("Select", None),
    "level": ("Select", None),
    "event": ("Data", 60),
    "message": ("Data", 500),
    "user": ("Link", None),
    "pos_register": ("Link", None),
    "shift": ("Link", None),
    "document_type": ("Link", None),
    "document": ("Dynamic Link", None),
    "fiscal_device": ("Link", None),
    "data": ("JSON", None),
    "duration_ms": ("Int", None),
    "versions": ("Data", 140),
    "client": ("Data", 250),
    "ip": ("Data", 45),
}


def _json(value):
    return value if isinstance(value, (dict, list)) else json.loads(value)


def _events(**values):
    event = {"event": "scan.input", "level": "info", "session_id": "s-1", "seq": 1, "message": "скан"}
    event.update(values)
    return [event]


class TestRoz300PosEventLog(HiveFirmTestCase):
    def setUp(self):
        from beeone_app.tests.factories.company import make_beeone_settings

        super().setUp()
        frappe.set_user("Administrator")
        # the store of a register needs «Роздрібна торгівля», its contract in its own currency «Облік у валютах» (KOM-010)
        make_beeone_settings(use_retail=1, use_multi_currency=1)
        self.cashier = make_user(roles=["Касир"]).name
        self.register = make_pos_register(cashiers=[{"user": self.cashier}]).name

    def tearDown(self):
        frappe.set_user("Administrator")
        super().tearDown()

    def _rows(self, **filters):
        return frappe.get_all(DOCTYPE, filters=filters, fields=["*"], order_by="creation asc")

    def test_structure_fields_and_types(self):
        meta = frappe.get_meta(DOCTYPE)
        for fieldname, (fieldtype, length) in FIELDS.items():
            field = meta.get_field(fieldname)
            self.assertIsNotNone(field, fieldname)
            self.assertEqual(field.fieldtype, fieldtype, fieldname)
            if length:
                self.assertEqual(int(field.length or 0), length, fieldname)
        self.assertEqual(meta.get_field("source").options.split("\n"), enums.ids("pos_event_source"))
        self.assertEqual(meta.get_field("level").options.split("\n"), enums.ids("pos_event_level"))
        for name in ("server_time", "session_id", "event", "level", "user", "pos_register"):
            self.assertTrue(meta.get_field(name).search_index, name)

    def test_enums_translated(self):
        self.assertEqual(enums.POS_EVENT_SOURCE, [("page", "РМК"), ("agent", "Програма каси"), ("server", "Сервер")])
        self.assertEqual(enums.POS_EVENT_LEVEL, [("info", "Інформація"), ("warning", "Попередження"), ("error", "Помилка")])

    def test_write_sets_server_fields(self):
        frappe.set_user(self.cashier)
        result = pos_log.write(_events(pos_register=self.register, user="someone@else.test", ip="1.2.3.4", server_time="2001-01-01 00:00:00"))
        self.assertEqual(result, {"written": 1, "rejected": []})
        frappe.set_user("Administrator")
        row = self._rows(session_id="s-1")[0]
        self.assertEqual(row.user, self.cashier)
        self.assertEqual(row.source, "page")
        self.assertNotEqual(str(row.server_time)[:4], "2001")
        self.assertNotEqual(row.ip, "1.2.3.4")

    def test_write_batch_limit(self):
        frappe.set_user(self.cashier)
        events = [{"event": "cart.add", "seq": i} for i in range(201)]
        self.assertFrappeError(lambda: pos_log.write(events), "Забагато подій в одному пакеті")

    def test_write_rejects_bad_level(self):
        frappe.set_user(self.cashier)
        result = pos_log.write(_events(pos_register=self.register, level="fatal") + _events(pos_register=self.register, seq=2))
        self.assertEqual(result["written"], 1)
        self.assertEqual(result["rejected"][0]["index"], 0)

    def test_cashier_only_own_register(self):
        other = make_pos_register().name
        frappe.set_user(self.cashier)
        self.assertFrappeError(lambda: pos_log.write(_events(pos_register=other)), f"Користувач не є касиром каси „{other}“")

    def test_masking_nested_secrets(self):
        frappe.set_user(self.cashier)
        data = {"request": {"headers": {"Authorization": 'Digest username="1", response="abc"'}, "password": "1234"}, "PIN": "9999", "auth": {"token": "t"}}
        pos_log.write(_events(pos_register=self.register, data=data, message='Authorization: Digest username="1", response="abc"'))
        frappe.set_user("Administrator")
        row = self._rows(session_id="s-1")[0]
        stored = _json(row.data)
        self.assertEqual(stored["request"]["headers"]["Authorization"], "••••")
        self.assertEqual(stored["request"]["password"], "••••")
        self.assertEqual(stored["PIN"], "••••")
        self.assertEqual(stored["auth"]["token"], "••••")
        self.assertNotIn("abc", row.message)

    def test_masking_card_number(self):
        frappe.set_user(self.cashier)
        pos_log.write(_events(pos_register=self.register, data={"card": "4149 4993 1234 5678", "note": "карта 4149499312345678"}))
        frappe.set_user("Administrator")
        stored = _json(self._rows(session_id="s-1")[0].data)
        self.assertEqual(stored["card"], "**** 5678")
        self.assertEqual(stored["note"], "карта **** 5678")

    def test_truncate_large_data(self):
        frappe.set_user(self.cashier)
        pos_log.write(_events(pos_register=self.register, data={"blob": "x" * 100 * 1024}))
        frappe.set_user("Administrator")
        stored = _json(self._rows(session_id="s-1")[0].data)
        self.assertLessEqual(len(json.dumps(stored, ensure_ascii=False).encode("utf-8")), 64 * 1024 + 64)
        self.assertTrue(stored["truncated"])

    def test_records_immutable(self):
        frappe.set_user(self.cashier)
        pos_log.write(_events(pos_register=self.register))
        frappe.set_user("Administrator")
        doc = frappe.get_doc(DOCTYPE, self._rows(session_id="s-1")[0].name)
        doc.message = "інше"
        self.assertFrappeError(doc.save, "Записи журналу дій каси не змінюються")
        self.assertFrappeError(lambda: frappe.delete_doc(DOCTYPE, doc.name), "Записи журналу дій каси не змінюються")

    def test_log_event_server_source(self):
        pos_log.log_event("kiosk.autosetup", message="створено касу", pos_register=self.register, data={"password": "x"})
        row = self._rows(event="kiosk.autosetup", pos_register=self.register)[0]
        self.assertEqual(row.source, "server")
        self.assertEqual(_json(row.data)["password"], "••••")
        # a broken event never raises
        pos_log.log_event(None)
        pos_log.log_event("x", level="nonsense")

    def test_roles(self):
        perms = {p.role: p for p in frappe.get_meta(DOCTYPE).permissions}
        self.assertTrue(perms["Адміністратор"].read)
        self.assertTrue(perms["Керівник"].read)
        self.assertTrue(perms["Касир"].if_owner)
        frappe.set_user(self.cashier)
        pos_log.write(_events(pos_register=self.register))
        frappe.set_user("Administrator")
        other = make_user(roles=["Касир"]).name
        frappe.set_user(other)
        self.assertEqual(frappe.get_list(DOCTYPE, filters={"session_id": "s-1"}), [])
