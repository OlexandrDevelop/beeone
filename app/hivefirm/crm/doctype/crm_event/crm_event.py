# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for DocType CRM Event (CRM-007): the HiveFirm document «Подія».

The name «Event» belongs to the Frappe core DocType (module Desk), so the document is «CRM Event».
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime, getdate, now_datetime

FULL_ACCESS_ROLES = {"System Manager", "Адміністратор", "Керівник"}
MAX_REMIND_BEFORE = 10080


def _is_full_access(user):
    return user == "Administrator" or bool(FULL_ACCESS_ROLES & set(frappe.get_roles(user)))


def _employees_of(user):
    return frappe.get_all("Employee", filters={"user": user}, pluck="name", ignore_permissions=True)


def has_permission(doc, ptype=None, user=None, **kwargs):
    user = user or frappe.session.user
    if _is_full_access(user) or ptype == "create":
        return True
    if doc.get("owner") == user:
        return True
    employees = set(_employees_of(user))
    if not employees:
        return False
    if doc.get("responsible") in employees:
        return True
    return any(
        row.get("participant_doctype") == "Employee" and row.get("participant") in employees
        for row in doc.get("participants") or []
    )


def permission_query_conditions(user=None):
    user = user or frappe.session.user
    if _is_full_access(user):
        return ""
    conditions = [f"`tabCRM Event`.`owner` = {frappe.db.escape(user)}"]
    employees = _employees_of(user)
    if employees:
        in_list = ", ".join(frappe.db.escape(name) for name in employees)
        conditions.append(f"`tabCRM Event`.`responsible` in ({in_list})")
        conditions.append(
            "`tabCRM Event`.`name` in (select `parent` from `tabCRM Event Participant` "
            f"where `parenttype` = 'CRM Event' and `participant_doctype` = 'Employee' and `participant` in ({in_list}))"
        )
    return "(" + " or ".join(conditions) + ")"


class CRMEvent(Document):
    def get_title(self):
        return self.subject

    def before_insert(self):
        if not any(row.role == "organizer" for row in self.get("participants") or []):
            self.append(
                "participants",
                {"participant_doctype": "Employee", "participant": self.responsible, "role": "organizer"},
            )

    def before_validate(self):
        if not self.posting_date:
            now = now_datetime()
            self.posting_date = getdate(now)
            self.posting_time = now.strftime("%H:%M:%S")
        # docs: a new event is «Заплановано» when start_at is in the future, otherwise «Виконано» (entered after the fact)
        if self.start_at and (not self.state or (self.is_new() and self.state == "planned")):
            self.state = "planned" if get_datetime(self.start_at) > now_datetime() else "done"

    def validate(self):
        self.validate_mandatory_fields()
        self.validate_party()
        self.validate_dates()
        self.validate_direction()
        self.validate_remind_before()
        self.validate_contact_person()
        self.validate_result()
        self.validate_participants()

    def validate_mandatory_fields(self):
        if not (self.subject or "").strip():
            frappe.throw(_("Не заповнено поле „Тема“"))
        if not self.responsible:
            frappe.throw(_("Не заповнено поле „Відповідальний“"))

    def validate_party(self):
        if not self.lead and not self.counterparty:
            frappe.throw(_("Вкажіть ліда або контрагента"))

    def validate_dates(self):
        if self.start_at and self.end_at and get_datetime(self.end_at) < get_datetime(self.start_at):
            frappe.throw(_("Закінчення раніше за початок"))

    def validate_direction(self):
        if self.event_kind in ("call", "email") and not self.direction:
            frappe.throw(_("Вкажіть напрям події"))

    def validate_remind_before(self):
        if self.remind_before is not None and not 0 <= int(self.remind_before) <= MAX_REMIND_BEFORE:
            frappe.throw(_("Нагадування можливе за 0–10080 хвилин"))

    def validate_contact_person(self):
        if not self.contact_person or not self.counterparty:
            return
        owner = frappe.db.get_value("Contact Person", self.contact_person, "counterparty")
        if owner != self.counterparty:
            frappe.throw(_("Контактна особа не належить контрагенту"))

    def validate_result(self):
        if self.state == "done" and not (self.result or "").strip():
            frappe.throw(_("Опишіть результат події"))

    def validate_participants(self):
        rows = self.get("participants") or []
        if not rows:
            return
        seen = set()
        for row in rows:
            key = (row.participant_doctype, row.participant)
            if key in seen:
                frappe.throw(_("Учасник {0} указаний двічі").format(row.participant))
            seen.add(key)
        organizers = [row for row in rows if row.role == "organizer"]
        if len(organizers) != 1:
            frappe.throw(_("У події має бути один організатор"))
