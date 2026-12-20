# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

from __future__ import annotations

import json

import frappe
from frappe.utils import cint, date_diff, flt, getdate, nowdate

from beeone_app.company.tax_parameters import tax_parameter

ALLOWED_ROLES = {"Administrator", "Адміністратор", "Бухгалтер", "Керівник податкового обліку"}

# Parameters and the "events" table of docs/пдв/формування-пн.md.
PARAMETERS = [
    {"fieldname": "organization", "label": "Організація", "required": True},
    {"fieldname": "date_from", "label": "Період з", "required": True},
    {"fieldname": "date_to", "label": "Період по", "required": True},
    {"fieldname": "counterparty", "label": "Контрагент", "required": False},
    {"fieldname": "mode", "label": "Режим", "required": True,
     "options": ["Окремі ПН", "Зведені за місяць"], "default": "Окремі ПН"},
    {"fieldname": "after", "label": "Дії після створення", "required": True,
     "options": ["Лише створити", "Створити і провести", "Створити, провести, підписати", "…і надіслати"],
     "default": "Створити і провести"},
]

EVENT_COLUMNS = [
    {"fieldname": "selected", "label": "Створити"},
    {"fieldname": "event_document", "label": "Документ першої події"},
    {"fieldname": "event_date", "label": "Дата події"},
    {"fieldname": "counterparty", "label": "Контрагент"},
    {"fieldname": "contract", "label": "Договір"},
    {"fieldname": "event_kind", "label": "Вид події"},
    {"fieldname": "base", "label": "База"},
    {"fieldname": "vat_amount", "label": "ПДВ"},
    {"fieldname": "no_invoice_reason", "label": "Тип причини"},
    {"fieldname": "register_deadline", "label": "Граничний строк реєстрації"},
    {"fieldname": "overdue_days", "label": "Днів прострочення"},
    {"fieldname": "estimated_penalty", "label": "Орієнтовний штраф"},
    {"fieldname": "note", "label": "Примітка"},
]

# Columns of the block «Вхідні ПН: звірка з ЄРПН».
RECONCILIATION_COLUMNS = [
    {"fieldname": "kind", "label": "Розбіжність"},
    {"fieldname": "counterparty", "label": "Контрагент"},
    {"fieldname": "erpn_reg_number", "label": "Номер у ЄРПН"},
    {"fieldname": "erpn_reg_date", "label": "Дата реєстрації в ЄРПН"},
    {"fieldname": "document", "label": "Вхідна ПН"},
    {"fieldname": "vat_amount", "label": "ПДВ"},
]
NOT_ENTERED = "Зареєстрована в ЄРПН, але не внесена"
NOT_REGISTERED = "Внесена, але не зареєстрована в ЄРПН"

# «Створити» is on when five days or fewer are left before the registration deadline, or it has passed.
AUTO_SELECT_DAYS = 5


def _check_access():
    if frappe.session.user != "Administrator" and not ALLOWED_ROLES.intersection(frappe.get_roles()):
        frappe.throw("Недостатньо прав для відкриття сторінки", frappe.PermissionError)


def register_deadline(event_date, organization=None):
    """The deadline by PKU art. 201.10 for an invoice composed on the event date (T-3028): the last day of the month for
    the 1st-15th, the 15th of the next month for the 16th-last day. `organization` is kept for the callers."""
    from beeone_app.vat.doctype.tax_invoice.tax_invoice import registration_deadline

    return registration_deadline(event_date)


def overdue_days(deadline, as_of=None):
    """Whole days after the deadline on the date; 0 when it has not passed."""
    if not deadline:
        return 0
    return max(date_diff(getdate(as_of or nowdate()), getdate(deadline)), 0)


def penalty_scale(organization=None, date=None):
    """PKU art. 120-1 scale from the Tax Parameter register: [(upper day limit or None, rate %)] in order.
    Tiers 1-4 (art. 120-1.1) are bounded by `penalty_days_tier1…4` (15, 30, 60, 365 days); over the last bound
    the rate of `penalty_rate_tier5` applies (art. 120-1.2: not registered within 365 days)."""
    date = date or nowdate()
    scale = []
    for tier in (1, 2, 3, 4):
        limit = tax_parameter(f"penalty_days_tier{tier}", organization, date)
        rate = tax_parameter(f"penalty_rate_tier{tier}", organization, date)
        if limit is None or rate is None:
            continue
        scale.append((cint(limit), flt(rate)))
    scale.sort()
    last = tax_parameter("penalty_rate_tier5", organization, date)
    if last is not None:
        scale.append((None, flt(last)))
    return scale


def estimated_penalty(vat_amount, days, organization=None, date=None):
    """The estimated penalty: the rate of the tier of the overdue days x the VAT amount; 0 when not overdue."""
    if days <= 0:
        return 0.0
    for limit, rate in penalty_scale(organization, date):
        if limit is None or days <= limit:
            return flt(flt(vat_amount) * rate / 100, 2)
    return 0.0


def event_row(organization, event, as_of=None):
    """The calculated columns of an event row: deadline, overdue days, estimated penalty, `selected`."""
    as_of = getdate(as_of or nowdate())
    deadline = register_deadline(event["event_date"], organization)
    days = overdue_days(deadline, as_of)
    row = dict(event)
    row["register_deadline"] = deadline
    row["overdue_days"] = days
    row["estimated_penalty"] = estimated_penalty(event.get("vat_amount"), days, organization, as_of)
    row["overdue"] = days > 0
    row["selected"] = int(deadline is not None and date_diff(deadline, as_of) <= AUTO_SELECT_DAYS)
    return row


@frappe.whitelist()
def fill_events(organization, date_from, date_to, counterparty=None, as_of=None):
    """Rests of the VAT First Event register (issued) above zero per first-event document with the deadline,
    overdue days and the estimated penalty."""
    _check_access()
    conditions = ["organization = %(organization)s", "direction = 'issued'", "event_date between %(date_from)s and %(date_to)s"]
    values = {"organization": organization, "date_from": getdate(date_from), "date_to": getdate(date_to)}
    if counterparty:
        conditions.append("counterparty = %(counterparty)s")
        values["counterparty"] = counterparty
    events = frappe.db.sql(
        f"""select event_document_type, event_document, counterparty, contract,
                   min(event_date) as event_date, sum(base) as base, sum(vat_amount) as vat_amount
            from `tabVAT First Event`
            where {" and ".join(conditions)}
            group by event_document_type, event_document, counterparty, contract
            having sum(base) > 0
            order by min(event_date), event_document""",
        values,
        as_dict=True,
    )
    return [event_row(organization, e, as_of) for e in events]


POST_AFTER = ("Створити і провести",)
CREATE_ONLY = "Лише створити"


@frappe.whitelist()
def execute(organization, events, mode="Окремі ПН", after="Створити і провести"):
    """«Виконати»: for every selected event one Tax Invoice by the first-event document (A1 of the invoice), in its own
    savepoint — an error of a row is written to its `note` and the other rows go on. `events`: JSON list of
    {event_document_type, event_document}. Returns the rows with `note` (the number of the invoice or the error)."""
    from beeone_app.vat.doctype.tax_invoice.tax_invoice_form import fill_by_base

    _check_access()
    if mode != "Окремі ПН":
        frappe.throw(frappe._("Режим „{0}“ недоступний: сформуйте зведену ПН документом").format(mode))
    if after not in (CREATE_ONLY, *POST_AFTER):
        frappe.throw(frappe._("Сертифікат підписанта недійсний: підписання й надсилання недоступні"))
    if isinstance(events, str):
        events = json.loads(events)
    if not frappe.db.get_value("Accounting Policy", {"organization": organization, "vat_payer": 1}, "name"):
        frappe.throw(frappe._("Організація „{0}“ не є платником ПДВ").format(organization))
    result = []
    for event in events or []:
        row = dict(event)
        point = "tig_row"
        frappe.db.savepoint(point)
        try:
            rest = frappe.db.sql(
                """select coalesce(sum(base), 0) from `tabVAT First Event`
                   where organization = %s and direction = 'issued' and event_document_type = %s and event_document = %s""",
                (organization, event["event_document_type"], event["event_document"]),
            )[0][0]
            if flt(rest) <= 0:
                frappe.throw(frappe._("Залишок за документом „{0}“ змінився: оновіть перелік").format(event["event_document"]))
            doc = frappe.new_doc("Tax Invoice")
            doc.operation_kind = "shipment"
            doc.base_document_type = event["event_document_type"]
            doc.base_document = event["event_document"]
            fill_by_base(doc)
            doc.insert()
            if after in POST_AFTER:
                doc.submit()
            row["tax_invoice"] = doc.name
            row["note"] = doc.get("invoice_number") or doc.name
        except Exception as error:
            frappe.db.rollback(save_point=point)
            row["note"] = str(error)
        result.append(row)
    return result


def _erpn_key(counterparty, number):
    return (counterparty or "", (number or "").strip())


@frappe.whitelist()
def reconcile_incoming(organization, date_from, date_to, erpn_rows=None):
    """Block «Вхідні ПН: звірка з ЄРПН».

    `erpn_rows` is the register received from the ERPN (list of dicts `counterparty`, `erpn_reg_number`,
    `erpn_reg_date`, `vat_amount`, JSON allowed). Returns a row for every ERPN invoice that has no
    Incoming Tax Invoice and for every Incoming Tax Invoice of the period that is not registered in the ERPN.
    """
    _check_access()
    if isinstance(erpn_rows, str):
        erpn_rows = json.loads(erpn_rows)
    erpn_rows = erpn_rows or []
    incoming = frappe.get_all(
        "Incoming Tax Invoice",
        filters={
            "organization": organization,
            "docstatus": ["<", 2],
            "deletion_mark": 0,
            "posting_date": ["between", [getdate(date_from), getdate(date_to)]],
        },
        fields=["name", "counterparty", "erpn_reg_number", "erpn_reg_date", "total_vat"],
        order_by="posting_date, name",
    )
    entered = {_erpn_key(i.counterparty, i.erpn_reg_number) for i in incoming if i.erpn_reg_number}
    registered = {_erpn_key(r.get("counterparty"), r.get("erpn_reg_number")) for r in erpn_rows}

    result = []
    for r in erpn_rows:
        if _erpn_key(r.get("counterparty"), r.get("erpn_reg_number")) in entered:
            continue
        result.append({
            "kind": NOT_ENTERED,
            "counterparty": r.get("counterparty"),
            "erpn_reg_number": r.get("erpn_reg_number"),
            "erpn_reg_date": r.get("erpn_reg_date"),
            "document": None,
            "vat_amount": flt(r.get("vat_amount"), 2),
        })
    for i in incoming:
        if i.erpn_reg_number and (not erpn_rows or _erpn_key(i.counterparty, i.erpn_reg_number) in registered):
            continue
        result.append({
            "kind": NOT_REGISTERED,
            "counterparty": i.counterparty,
            "erpn_reg_number": i.erpn_reg_number,
            "erpn_reg_date": i.erpn_reg_date,
            "document": i.name,
            "vat_amount": flt(i.total_vat, 2),
        })
    return result


@frappe.whitelist()
def get_layout() -> dict:
    """Return the static structure of the page; reads and writes nothing.

    Filling the events from the VAT First Event register and the batch creation
    of draft Tax Invoice documents are implemented by later tasks.
    """
    _check_access()
    return {
        "parameters": [dict(p) for p in PARAMETERS],
        "columns": [dict(c) for c in EVENT_COLUMNS],
        "reconciliation_columns": [dict(c) for c in RECONCILIATION_COLUMNS],
    }
