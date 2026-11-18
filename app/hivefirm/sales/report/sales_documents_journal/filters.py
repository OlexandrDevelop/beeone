"""PRD-161: selections, sorting and grouping of the Sales Documents Journal.

Source of truth: docs/продажі/журнал-документів-продажу.md (section «Відбори і групування»).
`apply_filters` works on the rows of `sources.collect_rows`; RLS is already applied by the sources.
"""

import frappe
from frappe import _
from frappe.utils import flt, get_first_day, get_last_day, getdate, nowdate

PERIOD_ERROR = "Кінець періоду раніше за початок"
GROUPINGS = ("doctype", "counterparty", "month")


def _as_list(value) -> list:
    if not value:
        return []
    if isinstance(value, str):
        return frappe.parse_json(value) if value.strip().startswith("[") else [value]
    return [v for v in value if v]


def default_filters() -> dict:
    """Initial selections: the current month, no other restrictions, no grouping."""
    today = getdate(nowdate())
    return {
        "date_from": get_first_day(today),
        "date_to": get_last_day(today),
        "doctypes": [],
        "counterparty": None,
        "organization": None,
        "responsible": None,
        "state": None,
        "only_mine": 0,
        "only_unposted": 0,
        "group_by": None,
    }


def check_filters(filters) -> None:
    """Server-side checks of the selection restrictions, the same as in the form."""
    date_from, date_to = filters.get("date_from"), filters.get("date_to")
    if date_from and date_to and getdate(date_from) > getdate(date_to):
        frappe.throw(_(PERIOD_ERROR), frappe.ValidationError)
    counterparty = filters.get("counterparty")
    if counterparty and frappe.db.get_value("Counterparty", counterparty, "is_group"):
        frappe.throw(_("Не можна вибрати групу „{0}“").format(counterparty), frappe.ValidationError)
    group_by = filters.get("group_by")
    if group_by and group_by not in GROUPINGS:
        frappe.throw(_("Невідоме групування «{0}»").format(group_by), frappe.ValidationError)


def _current_employee(user):
    return frappe.db.get_value("Employee", {"user": user, "deletion_mark": 0}, "name") or None


def _owners(rows) -> dict:
    """`owner` of every row that does not carry it: {(doctype, name): owner}."""
    owners = {}
    by_doctype = {}
    for row in rows:
        if "owner" not in row:
            by_doctype.setdefault(row["doctype"], []).append(row["name"])
    for doctype, names in by_doctype.items():
        for rec in frappe.get_all(doctype, filters={"name": ["in", names]}, fields=["name", "owner"]):
            owners[(doctype, rec.name)] = rec.owner
    return owners


def _day(value):
    return getdate(value) if value else None


def _sort_key(row):
    posting = row.get("posting_date")
    return (posting is not None, posting.isoformat() if posting else "", str(row.get("name") or ""))


def _month(row) -> str:
    return row["posting_date"].strftime("%Y-%m") if row.get("posting_date") else ""


def group_rows(rows, group_by) -> list:
    """Group rows (`is_group` = 1, `indent` 0, the sum of `document_amount`) followed by their documents (indent 1)."""
    groups = {}
    for row in rows:
        value = _month(row) if group_by == "month" else row.get(group_by)
        groups.setdefault(value or "", []).append(row)
    result = []
    for value in sorted(groups):
        children = groups[value]
        result.append({
            "group": value, "dimension": group_by, "is_group": 1, "indent": 0,
            "document_amount": sum(flt(r.get("document_amount")) for r in children),
        })
        result.extend({**r, "indent": 1} for r in children)
    return result


def apply_filters(rows, filters=None, user=None) -> list:
    """Rows selected by the filters, newest first (then by number descending), grouped when `group_by` is set."""
    flt_ = frappe._dict(filters or {})
    check_filters(flt_)
    user = user or frappe.session.user
    date_from, date_to = _day(flt_.get("date_from")), _day(flt_.get("date_to"))
    doctypes = _as_list(flt_.get("doctypes"))
    only_mine = bool(flt_.get("only_mine")) and str(flt_.get("only_mine")) not in ("0", "False")
    only_unposted = bool(flt_.get("only_unposted")) and str(flt_.get("only_unposted")) not in ("0", "False")
    owners = _owners(rows) if only_mine else {}
    employee = _current_employee(user) if only_mine else None

    selected = []
    for row in rows:
        day = _day(row.get("posting_date"))
        if date_from and (not day or day < date_from):
            continue
        if date_to and (not day or day > date_to):
            continue
        if doctypes and row.get("doctype") not in doctypes:
            continue
        if flt_.get("counterparty") and row.get("counterparty") != flt_.counterparty:
            continue
        if flt_.get("organization") and row.get("organization") != flt_.organization:
            continue
        if flt_.get("responsible") and row.get("responsible") != flt_.responsible:
            continue
        if flt_.get("state") and row.get("state") != flt_.state:
            continue
        if only_unposted and row.get("docstatus") != 0:
            continue
        if only_mine:
            owner = row.get("owner") or owners.get((row.get("doctype"), row.get("name")))
            if owner != user and not (employee and row.get("responsible") == employee):
                continue
        selected.append(row)

    selected.sort(key=_sort_key, reverse=True)
    if flt_.get("group_by"):
        return group_rows(selected, flt_.group_by)
    return selected
