"""PRD-160: sources of the Sales Documents Journal (docs/продажі/журнал-документів-продажу.md).

`SOURCES` lists the DocTypes of the journal with the condition of showing; `collect_rows` reads every source
through `frappe.get_list`, so the rights on the DocType and the RLS (organizations, counterparty groups) apply to each.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

import frappe

POSTED = "Проведено"
NOT_POSTED = "Не проведено"
STOREKEEPER = "Комірник"
STOREKEEPER_DOCTYPES = ("Sales Shipment", "Customer Return")
FULL_ACCESS_ROLES = {"Менеджер з продажу", "Бухгалтер", "Керівник", "Адміністратор", "System Manager"}
ORDER_STATE = "Customer Order State"

COMMON_FIELDS = (
    "name", "posting_date", "posting_time", "counterparty", "contract", "document_amount", "currency",
    "organization", "responsible", "comment", "docstatus", "deletion_mark",
)

# option: the whole DocType is shown only with this option; kind_option: {operation_kind: option} hides those kinds.
SOURCES = [
    {"doctype": "Customer Order", "option": None, "kind_option": {"work_order": "use_work_orders"},
     "has_kind": True, "has_state": True, "has_department": True},
    {"doctype": "Sales Invoice for Payment", "option": None, "kind_option": {}, "has_kind": False, "has_state": False,
     "has_department": False},
    {"doctype": "Sales Shipment", "option": None, "kind_option": {"commission_transfer": "use_commission_out"},
     "has_kind": True, "has_state": False, "has_department": True},
    {"doctype": "Service Act", "option": None, "kind_option": {}, "has_kind": False, "has_state": False,
     "has_department": True},
    {"doctype": "Customer Return", "option": None, "kind_option": {}, "has_kind": True, "has_state": False,
     "has_department": True},
    {"doctype": "Commission Agent Report", "option": "use_commission_out", "kind_option": {},
     "has_kind": False, "has_state": False, "has_department": True},
]


def _enabled(option: str) -> bool:
    from beeone_app.company.settings import is_enabled

    return bool(is_enabled(option))


def allowed_doctypes(user=None) -> set[str] | None:
    """DocTypes limited by the role: the storekeeper sees only shipments and returns; None = no role limit."""
    roles = set(frappe.get_roles(user or frappe.session.user))
    if STOREKEEPER in roles and not roles & FULL_ACCESS_ROLES:
        return set(STOREKEEPER_DOCTYPES)
    return None


def active_sources(user=None) -> list[dict]:
    """Sources shown for the user: by the options of the settings and by the role."""
    limit = allowed_doctypes(user)
    result = []
    for source in SOURCES:
        if source["option"] and not _enabled(source["option"]):
            continue
        if limit is not None and source["doctype"] not in limit:
            continue
        result.append(source)
    return result


def combine_datetime(posting_date, posting_time):
    """Date and time of the document as one datetime."""
    if not posting_date:
        return None
    day = posting_date.date() if isinstance(posting_date, datetime) else posting_date
    if isinstance(day, str):
        day = frappe.utils.getdate(day)
    if isinstance(posting_time, timedelta):
        return datetime.combine(day, time.min) + posting_time
    if isinstance(posting_time, time):
        return datetime.combine(day, posting_time)
    if posting_time:
        return datetime.combine(day, frappe.utils.get_time(posting_time))
    return datetime.combine(day, time.min)


def _order_states() -> dict:
    rows = frappe.get_all(ORDER_STATE, fields=["name", "title", "color"])
    return {r.name: r for r in rows}


def _hidden_kinds(source: dict) -> list[str]:
    return [kind for kind, option in source["kind_option"].items() if not _enabled(option)]


def read_source(source: dict, states: dict | None = None) -> list[dict]:
    """Rows of one source (draft and posted; cancelled are not read), already in the columns of the journal."""
    doctype = source["doctype"]
    fields = list(COMMON_FIELDS)
    if source["has_kind"]:
        fields.append("operation_kind")
    if source["has_state"]:
        fields.append("order_state")
    if source["has_department"]:
        fields.append("department")
    filters = [[doctype, "docstatus", "in", [0, 1]]]
    hidden = _hidden_kinds(source)
    if hidden:
        filters.append([doctype, "operation_kind", "not in", hidden])
    states = states if states is not None else _order_states()
    rows = []
    for rec in frappe.get_list(doctype, fields=fields, filters=filters, limit_page_length=0):
        state_color = None
        if source["has_state"]:
            state_row = states.get(rec.get("order_state"))
            state = (state_row.title if state_row else None) or rec.get("order_state") or NOT_POSTED
            state_color = state_row.color if state_row else None
        else:
            state = POSTED if rec.get("docstatus") == 1 else NOT_POSTED
        rows.append({
            "doctype": doctype,
            "name": rec.name,
            "posting_date": combine_datetime(rec.get("posting_date"), rec.get("posting_time")),
            "counterparty": rec.get("counterparty"),
            "contract": rec.get("contract"),
            "operation_kind": (rec.get("operation_kind") or "") if source["has_kind"] else "",
            "state": state,
            "document_amount": rec.get("document_amount"),
            "currency": rec.get("currency"),
            "organization": rec.get("organization"),
            "responsible": rec.get("responsible"),
            "department": rec.get("department") if source["has_department"] else None,
            "comment": rec.get("comment"),
            "docstatus": rec.get("docstatus"),
            "deletion_mark": rec.get("deletion_mark") or 0,
            "state_color": state_color,
        })
    return rows


def collect_rows(user=None) -> list[dict]:
    """All rows of the journal from the active sources."""
    states = _order_states()
    rows = []
    for source in active_sources(user):
        rows.extend(read_source(source, states))
    return rows
