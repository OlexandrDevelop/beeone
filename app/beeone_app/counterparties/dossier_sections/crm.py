"""Dossier section «Взаємодія» (KNT-060): CRM events and tasks of the counterparty in the period, newest first.

Events are taken by `start_at`, tasks by `due_date`. The organization and contract filters do not apply here:
CRM records carry neither. The section exists only while `use_crm` is on (see dossier.build_sections).
"""

import frappe
from frappe.utils import add_days, get_datetime, getdate

from beeone_app.counterparties import dossier
from beeone_app.counterparties.dossier_sections._common import column
from beeone_app.crm import enums as crm_enums

SECTION_ID = "crm"
KIND_EVENT = "Подія"
KIND_TASK = "Завдання"


def _label(enum_name, value):
    try:
        return crm_enums.label(enum_name, value) if value else ""
    except KeyError:
        return value or ""


def _period(filters):
    date_from = getdate(filters.get("date_from")) if filters.get("date_from") else getdate("1900-01-01")
    date_to = getdate(filters.get("date_to")) if filters.get("date_to") else getdate()
    # the whole last day: the stamps are date-times
    return date_from, add_days(date_to, 1)


def _in_period(doctype, date_field, filters, fields):
    start, end = _period(filters)
    return frappe.get_list(
        doctype,
        filters={
            "counterparty": filters.get("counterparty"),
            date_field: ["between", [start, add_days(end, -1)]],
        },
        fields=["name", *fields],
        limit_page_length=0,
    )


def _rows(filters):
    rows = []
    for event in _in_period(
        "CRM Event",
        "start_at",
        filters,
        ["subject", "event_kind", "start_at", "contact_person", "responsible", "state"],
    ):
        rows.append(
            {
                "c_date": event.start_at,
                "c_kind": KIND_EVENT,
                "c_type": _label("event_kind", event.event_kind),
                "c_subject": event.subject,
                "c_person": event.contact_person,
                "c_responsible": event.responsible,
                "c_state": _label("event_state", event.state),
                "c_doctype": "CRM Event",
                "c_name": event.name,
            }
        )
    for task in _in_period(
        "Task Entry",
        "due_date",
        filters,
        ["subject", "priority", "due_date", "assignee", "state"],
    ):
        rows.append(
            {
                "c_date": task.due_date,
                "c_kind": KIND_TASK,
                "c_type": _label("task_priority", task.priority),
                "c_subject": task.subject,
                "c_person": None,
                "c_responsible": task.assignee,
                "c_state": _label("task_state", task.state),
                "c_doctype": "Task Entry",
                "c_name": task.name,
            }
        )
    rows.sort(key=lambda r: (get_datetime(r["c_date"]), r["c_name"]), reverse=True)
    return rows


def build(filters):
    return {
        "id": SECTION_ID,
        "title": dossier.SECTION_TITLES[SECTION_ID],
        "columns": [
            column("c_date", "Дата", "Datetime"),
            column("c_kind", "Вид"),
            column("c_type", "Тип / канал"),
            column("c_subject", "Предмет"),
            column("c_person", "Контактна особа", "Link"),
            column("c_responsible", "Відповідальний", "Link"),
            column("c_state", "Стан"),
        ],
        "rows": _rows(filters),
    }


dossier.SECTION_BUILDERS[SECTION_ID] = build
