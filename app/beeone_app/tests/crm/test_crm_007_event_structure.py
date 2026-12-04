# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Contract tests for CRM-007: Подія CRM — структура документа (DocType «CRM Event»).

Source of truth: docs/crm/подія.md and docs/crm/перерахування.md (sections «Призначення»,
«Нумерація і дата», «Поля шапки», «Табличні частини», «Поведінка полів», «Перевірки при записі»,
«Статуси», «Права»).

Discrepancies between tasks/crm/CRM-007-подія-структура.md and the docs (the docs win, the spec is not changed):
1. Spec fields event_type (phone_call/meeting/email/message), event_date, theme, content, is_completed
   and deletion_mark do not exist in the docs. Docs: event_kind (call/meeting/email/sms/other),
   start_at + end_at, subject (Data 250), description, state (planned/done/missed/cancelled).
   An event is a document, so it has no deletion_mark.
2. Spec: contact_person Data(100), responsible Link User, counterparty Dynamic Link.
   Docs: contact_person Link Contact Person, responsible Link Employee, counterparty Link Counterparty,
   related_document is the Dynamic Link.
3. Spec misses posting_date/posting_time, direction, all_day, location, lead, related_document, remind_before,
   result, next_action, the table «Учасники» (participants) and the permissions.
4. Name conflict: Frappe core already owns the DocType «Event» (module Desk, used by the calendar and
   notifications); a second DocType with the same name would overwrite it at migrate. As with «Task» -> «Task Entry»
   the HiveFirm document «Event» is therefore the DocType «CRM Event» (folder crm_event, class CRMEvent),
   its table is «CRM Event Participant».

Deferred (objects of other tasks do not exist yet, no stubs): DocType «Lead» (CRM-004) is not required to exist,
so no test inserts an event with a lead; only the JSON link target «Lead» is checked.
"""

import csv
from beeone_app.tests.base import desk_names
import importlib
import json
from pathlib import Path

import frappe

from beeone_app.crm.enums import ENUMS
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag

DOCTYPE = "CRM Event"
CHILD = "CRM Event Participant"
PKG = Path(__file__).resolve().parents[2]

FUTURE = "2030-05-20 10:00:00"
FUTURE_END = "2030-05-20 10:30:00"
PAST = "2026-01-10 10:00:00"
PAST_END = "2026-01-10 10:30:00"


def _options(field):
    return [o.strip() for o in (field.get("options") or "").splitlines() if o.strip()]


def _enum_ids(name):
    return [value for value, _label in ENUMS[name]]


class TestCrm007EventStructure(HiveFirmTestCase):
    module = "crm"

    # ------------------------------------------------------------------ helpers
    def _json(self, folder):
        path = PKG / "crm" / "doctype" / folder / f"{folder}.json"
        self.assertTrue(path.is_file(), f"DocType JSON is missing: {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self, folder=None):
        data = self._json(folder or "crm_event")
        return {f["fieldname"]: f for f in data["fields"]}

    def _controller(self):
        module = importlib.import_module("beeone_app.crm.doctype.crm_event.crm_event")
        self.assertTrue(hasattr(module, "CRMEvent"), "class CRMEvent is missing in crm_event.py")
        return module.CRMEvent

    def _employee(self):
        from beeone_app.tests.factories.payroll import make_employee

        return make_employee()

    def _values(self, **over):
        from beeone_app.tests.factories import make

        data = {
            "doctype": DOCTYPE,
            "event_kind": "meeting",
            "state": "planned",
            "subject": f"Зустріч {make_tag()}",
            "start_at": FUTURE,
            "end_at": FUTURE_END,
            "counterparty": make("Counterparty").name,
            "responsible": self._employee().name,
        }
        data.update(over)
        return data

    def _doc(self, **over):
        return frappe.get_doc(self._values(**over))

    def _insert(self, **over):
        doc = self._doc(**over)
        doc.insert(ignore_permissions=True)
        return doc

    def _csv(self):
        path = PKG / "crm" / "translations" / "uk.csv"
        self.assertTrue(path.is_file(), f"uk.csv is missing: {path}")
        with path.open(encoding="utf-8", newline="") as stream:
            return {row[0]: row[1] for row in csv.reader(stream) if len(row) >= 2}

    # ------------------------------------------------------------------ structure
    def test_doctype_header(self):
        data = self._json("crm_event")
        self.assertEqual(data["name"], DOCTYPE)
        self.assertEqual(data["module"], "CRM")
        self.assertFalse(data.get("is_submittable"), "docs: document is not posted")
        self.assertFalse(data.get("istable"))
        self.assertEqual(data.get("autoname"), "ПД-.YYYY.-.#####")
        self.assertEqual(data.get("title_field"), "subject")
        self.assertIn("subject", data.get("search_fields", ""))

    def test_no_conflict_with_frappe_event(self):
        """Frappe's own DocType «Event» is untouched and HiveFirm ships no DocType named «Event»."""
        self.assertFalse(
            (PKG / "crm" / "doctype" / "event").exists(),
            "folder crm/doctype/event would redefine the Frappe core DocType 'Event'",
        )
        self.assertEqual(frappe.db.get_value("DocType", "Event", "module"), "Desk")
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), f"DocType '{DOCTYPE}' is not installed")
        self.assertEqual(frappe.db.get_value("DocType", DOCTYPE, "module"), "CRM")

    def test_header_fields_and_types(self):
        f = self._fields()
        expected = {
            "subject": "Data", "event_kind": "Select", "direction": "Select", "state": "Select",
            "start_at": "Datetime", "end_at": "Datetime", "all_day": "Check", "location": "Data",
            "lead": "Link", "counterparty": "Link", "contact_person": "Link",
            "related_doctype": "Select", "related_document": "Dynamic Link", "responsible": "Link",
            "remind_before": "Int", "description": "Text", "result": "Text", "next_action": "Link",
            "comment": "Text", "participants": "Table",
        }
        for name, fieldtype in expected.items():
            self.assertIn(name, f, f"field {name} is missing (docs/crm/подія.md)")
            self.assertEqual(f[name]["fieldtype"], fieldtype, name)
        self.assertIn(f["posting_date"]["fieldtype"], ("Date", "Datetime"))
        if f["posting_date"]["fieldtype"] == "Date":
            self.assertEqual(f["posting_time"]["fieldtype"], "Time")

    def test_defective_spec_fields_absent(self):
        f = self._fields()
        for name in ("event_type", "event_date", "theme", "content", "is_completed", "deletion_mark"):
            self.assertNotIn(name, f, f"{name} comes from the defective spec, not from the docs")
        self.assertEqual(frappe.db.exists("DocType", "Event"), "Event")  # the core one stays

    def test_field_attributes(self):
        f = self._fields()
        for name in ("event_kind", "state", "subject", "start_at", "end_at", "responsible"):
            self.assertTrue(f[name].get("reqd"), f"{name} must be mandatory")
        self.assertEqual(int(f["subject"]["length"]), 250)
        self.assertEqual(int(f["location"]["length"]), 250)
        self.assertEqual(f["lead"]["options"], "Lead")
        self.assertEqual(f["counterparty"]["options"], "Counterparty")
        self.assertEqual(f["contact_person"]["options"], "Contact Person")
        self.assertEqual(f["responsible"]["options"], "Employee")
        self.assertEqual(f["next_action"]["options"], "Task Entry")
        self.assertTrue(f["next_action"].get("read_only"))
        self.assertEqual(f["related_document"]["options"], "related_doctype")
        self.assertEqual(
            _options(f["related_doctype"]),
            ["Customer Order", "Sales Shipment", "Sales Invoice For Payment"],
        )
        self.assertEqual(str(f["remind_before"].get("default")), "15")
        self.assertEqual(f["participants"]["options"], CHILD)

    def test_enum_fields_use_crm_001_ids(self):
        f = self._fields()
        for field, enum in (("event_kind", "event_kind"), ("direction", "event_direction"), ("state", "event_state")):
            self.assertEqual(_options(f[field]), _enum_ids(enum), field)
        self.assertEqual(f["event_kind"].get("default"), "call")
        self.assertEqual(f["direction"].get("default"), "outgoing")
        self.assertEqual(f["state"].get("default"), "planned")

    def test_participants_table(self):
        data = self._json("crm_event_participant")
        self.assertEqual(data["name"], CHILD)
        self.assertTrue(data.get("istable"))
        f = {x["fieldname"]: x for x in data["fields"]}
        self.assertEqual(f["participant_doctype"]["options"], "DocType")
        self.assertEqual(f["participant"]["fieldtype"], "Dynamic Link")
        self.assertEqual(f["participant"]["options"], "participant_doctype")
        self.assertTrue(f["participant"].get("reqd"))
        self.assertTrue(f["participant_doctype"].get("reqd"))
        self.assertEqual(f["role"]["fieldtype"], "Select")
        self.assertTrue(f["role"].get("reqd"))
        self.assertEqual(_options(f["role"]), ["organizer", "participant", "optional"])
        self.assertEqual(f["confirmed"]["fieldtype"], "Check")
        mod = importlib.import_module("beeone_app.crm.doctype.crm_event_participant.crm_event_participant")
        self.assertTrue(hasattr(mod, "CRMEventParticipant"))

    def test_permissions_json(self):
        perms = {p["role"]: p for p in self._json("crm_event")["permissions"]}
        for role in ("Керівник", "Менеджер з продажу"):
            for right in ("read", "write", "create"):
                self.assertTrue(perms[role].get(right), f"{role} must have {right}")
        for role in ("Комірник", "Закупівельник", "Бухгалтер"):
            if role in perms:
                self.assertFalse(perms[role].get("write"), role)
                self.assertFalse(perms[role].get("create"), role)

    def test_hooks_registered(self):
        from beeone_app import hooks

        self.assertIn(DOCTYPE, hooks.has_permission)
        self.assertIn(DOCTYPE, hooks.permission_query_conditions)
        for path in (hooks.has_permission[DOCTYPE], hooks.permission_query_conditions[DOCTYPE]):
            module, _, func = path.rpartition(".")
            self.assertTrue(callable(getattr(importlib.import_module(module), func)), path)

    def test_desk_registration(self):
        from beeone_app.crm.platform import DESK

        self.assertIn(DOCTYPE, desk_names(DESK["crm"]))
        self.assertIn("Task Entry", desk_names(DESK["crm"]), "append-only: earlier entries stay")

    def test_translations_uk(self):
        tr = self._csv()
        labels = {DOCTYPE, CHILD}
        for folder in ("crm_event", "crm_event_participant"):
            labels.update(x["label"] for x in self._json(folder)["fields"] if x.get("label"))
        missing = sorted(k for k in labels if not tr.get(k))
        self.assertEqual(missing, [], f"missing in beeone_app/crm/translations/uk.csv: {missing}")
        for message in (
            "Вкажіть ліда або контрагента",
            "Закінчення раніше за початок",
            "Опишіть результат події",
            "Не заповнено поле „Тема“",
            "Не заповнено поле „Відповідальний“",
        ):
            self.assertEqual(tr.get(message), message, f"message not translated: {message}")

    # ------------------------------------------------------------------ server checks
    def test_controller_title(self):
        self._controller()
        doc = self._doc(subject="Дзвінок щодо угоди")
        self.assertEqual(doc.get_title(), "Дзвінок щодо угоди")

    def test_subject_and_responsible_required(self):
        self._controller()
        self.assertFrappeError(self._doc(subject="").validate, "Не заповнено поле „Тема“")
        self.assertFrappeError(self._doc(responsible="").validate, "Не заповнено поле „Відповідальний“")

    def test_lead_or_counterparty_required(self):
        self._controller()
        self.assertFrappeError(self._doc(counterparty=None).validate, "Вкажіть ліда або контрагента")

    def test_end_not_before_start(self):
        self._controller()
        self.assertFrappeError(
            self._doc(start_at=FUTURE, end_at="2030-05-20 09:00:00").validate,
            "Закінчення раніше за початок",
        )
        self._doc(start_at=FUTURE, end_at=FUTURE).validate()

    def test_done_requires_result(self):
        self._controller()
        self.assertFrappeError(
            self._doc(state="done", start_at=PAST, end_at=PAST_END, result="").validate,
            "Опишіть результат події",
        )
        self._doc(state="done", start_at=PAST, end_at=PAST_END, result="Домовились про відвантаження").validate()

    def test_direction_required_for_call_and_email(self):
        self._controller()
        for kind in ("call", "email"):
            with self.assertRaises(frappe.ValidationError, msg=kind):
                self._doc(event_kind=kind, direction="").validate()
        self._doc(event_kind="call", direction="incoming").validate()
        self._doc(event_kind="meeting", direction="").validate()

    def test_remind_before_range(self):
        self._controller()
        for bad in (-1, 10081):
            with self.assertRaises(frappe.ValidationError, msg=str(bad)):
                self._doc(remind_before=bad).validate()
        for good in (0, 10080):
            self._doc(remind_before=good).validate()

    def test_contact_person_belongs_to_counterparty(self):
        from beeone_app.tests.factories import make

        self._controller()
        cp = make("Counterparty")
        own = make("Contact Person", counterparty=cp.name)
        foreign = make("Contact Person")
        self._doc(counterparty=cp.name, contact_person=own.name).validate()
        with self.assertRaises(frappe.ValidationError):
            self._doc(counterparty=cp.name, contact_person=foreign.name).validate()

    def test_participants_rules(self):
        self._controller()
        emp = self._employee()
        other = self._employee()

        def row(employee, role):
            return {"participant_doctype": "Employee", "participant": employee.name, "role": role}

        # duplicate participant
        with self.assertRaises(frappe.ValidationError):
            self._doc(participants=[row(emp, "organizer"), row(emp, "participant")]).validate()
        # no organizer, two organizers
        with self.assertRaises(frappe.ValidationError):
            self._doc(participants=[row(emp, "participant")]).validate()
        with self.assertRaises(frappe.ValidationError):
            self._doc(participants=[row(emp, "organizer"), row(other, "organizer")]).validate()
        self._doc(participants=[row(emp, "organizer"), row(other, "optional")]).validate()

    def test_responsible_becomes_organizer_and_defaults(self):
        doc = self._insert()
        self.assertTrue(doc.name.startswith("ПД-"), doc.name)
        self.assertTrue(doc.posting_date)
        self.assertEqual(doc.owner, frappe.session.user)
        organizers = [r for r in doc.participants if r.role == "organizer"]
        self.assertEqual([r.participant for r in organizers], [doc.responsible])
        self.assertEqual(organizers[0].participant_doctype, "Employee")

    def test_state_default_by_start(self):
        planned = self._insert(state=None, start_at=FUTURE, end_at=FUTURE_END)
        self.assertEqual(planned.state, "planned")
        done = self._insert(state=None, start_at=PAST, end_at=PAST_END, result="Відбулась")
        self.assertEqual(done.state, "done")

    def test_names_are_unique(self):
        self.assertNotEqual(self._insert().name, self._insert().name)

    # ------------------------------------------------------------------ roles: real actions
    def test_head_can_create_read_and_change_all(self):
        mine = self._insert()
        with self.as_user(["Керівник"]):
            created = frappe.get_doc(self._values()).insert()
            self.assertTrue(created.name)
            self.assertIn(mine.name, [d.name for d in frappe.get_list(DOCTYPE, limit_page_length=0)])
            doc = frappe.get_doc(DOCTYPE, mine.name)
            doc.comment = "head"
            doc.save()

    def test_sales_manager_sees_and_changes_only_own(self):
        foreign = self._insert()
        emp = self._employee()
        own_values = self._values(responsible=emp.name)
        invited_values = self._values(
            participants=[
                {"participant_doctype": "Employee", "participant": foreign.responsible, "role": "organizer"},
                {"participant_doctype": "Employee", "participant": emp.name, "role": "participant"},
            ]
        )
        with self.as_user(["Менеджер з продажу"]):
            frappe.db.set_value("Employee", emp.name, "user", frappe.session.user)
            own = frappe.get_doc(own_values).insert()
            invited = frappe.get_doc(invited_values).insert(ignore_permissions=True)
            names = [d.name for d in frappe.get_list(DOCTYPE, limit_page_length=0)]
            self.assertIn(own.name, names)
            self.assertIn(invited.name, names, "a participant sees the event")
            self.assertNotIn(foreign.name, names)
            own.comment = "mine"
            own.save()
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(DOCTYPE, foreign.name).check_permission("write")

    def test_storekeeper_cannot_create_change_or_list(self):
        existing = self._insert()
        values = self._values()
        with self.as_user(["Комірник"]):
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(values).insert()
            with self.assertRaises(frappe.PermissionError):
                doc = frappe.get_doc(DOCTYPE, existing.name)
                doc.comment = "x"
                doc.save()
            with self.assertRaises(frappe.PermissionError):
                frappe.get_list(DOCTYPE)

    # ------------------------------------------------------------------ factory
    def test_factory_make_crm_event(self):
        from beeone_app.tests.factories.crm import make_crm_event
        from beeone_app.tests.factories import make

        first = make_crm_event()
        second = make_crm_event()
        self.assertEqual(first.doctype, DOCTYPE)
        self.assertNotEqual(first.name, second.name)
        self.assertNotEqual(first.subject, second.subject)
        self.assertTrue(frappe.db.exists(DOCTYPE, first.name))
        self.assertTrue(first.counterparty and first.responsible)
        self.assertTrue(frappe.db.exists("Employee", first.responsible))
        self.assertEqual(make_crm_event(event_kind="call", direction="incoming").direction, "incoming")
        self.assertEqual(make(DOCTYPE).doctype, DOCTYPE)
