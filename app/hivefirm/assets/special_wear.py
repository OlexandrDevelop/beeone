# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Register «Special Wear In Use» (MAI-036): control of negative balances and the queries of lots.

A lot is one line of a posted special wear issue (`issue_line`). Read by the return, the write-off, the monthly
write-off of the cost and the special wear in use report.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from hivefirm.core import balances as core_balances

REGISTER = "Special Wear In Use"
KEY_DIMENSIONS = ("organization", "employee", "department", "item", "issue_line")
RESOURCES = ("quantity", "cost", "unexpensed")
QUANTITY_EPSILON = 0.0005
AMOUNT_EPSILON = 0.005


def _number(value):
    """A quantity without extra zeros and with a decimal comma: 12, 2,5."""
    text = f"{flt(value, 3):f}".rstrip("0").rstrip(".")
    return (text or "0").replace(".", ",")


def _rows(movements):
    """The rows of the register: `movements` is either the rows or the dict {register: rows} of the document."""
    if isinstance(movements, dict):
        return movements.get(REGISTER) or []
    return movements or []


def _holder_title(employee, department):
    if employee:
        return frappe.db.get_value("Employee", employee, "title") or employee
    if department:
        return frappe.db.get_value("Business Unit", department, "title") or department
    return ""


def check_special_wear(doc, movements):
    """Check the lots changed by `doc`: `quantity`, `cost` and `unexpensed` may not go below 0, nobody may override.

    Only lots that the document decreases are checked. The register is already written when the check runs, so the
    balance before the document is the balance after it plus the decrease. On cancelling a posting the sign flips.
    """
    unposting = doc.docstatus == 2
    changes = {}
    for row in _rows(movements):
        key = tuple((row.get(d) or None) for d in KEY_DIMENSIONS)
        old = changes.get(key, (0.0, 0.0, 0.0))
        changes[key] = tuple(o + flt(row.get(r)) for o, r in zip(old, RESOURCES, strict=True))

    for values, delta in changes.items():
        if unposting:
            delta = tuple(-v for v in delta)
        if all(v >= 0 for v in delta):
            continue
        key = dict(zip(KEY_DIMENSIONS, values, strict=True))
        after = core_balances.exact_balance(REGISTER, KEY_DIMENSIONS, key, RESOURCES, lock=True)
        if (
            after["quantity"] >= -QUANTITY_EPSILON
            and after["cost"] >= -AMOUNT_EPSILON
            and after["unexpensed"] >= -AMOUNT_EPSILON
        ):
            continue
        taken = max(-delta[0], 0.0)
        frappe.throw(
            _("У {0} немає {1} в кількості {2}: в експлуатації {3}").format(
                _holder_title(key["employee"], key["department"]),
                frappe.db.get_value("Item", key["item"], "item_name") or key["item"],
                _number(taken),
                _number(after["quantity"] + taken),
            ),
            frappe.ValidationError,
        )


def balances(at=None, filters=None, group_by=None):
    """Balances of the register on the end of day `at` grouped by `group_by` (all dimensions when None)."""
    from frappe.beeone.registers.query import balance as register_balance

    return register_balance(REGISTER, at=at, filters=filters, group_by=group_by, resources=list(RESOURCES))


def _lots(at=None, filters=None, only_positive="quantity"):
    """Lots with a positive balance of `only_positive`, enriched with the issue date and the attributes."""
    rows = [r for r in balances(at=at, filters=filters, group_by=list(KEY_DIMENSIONS)) if flt(r.get(only_positive)) > 0]
    if not rows:
        return []
    lines = [r["issue_line"] for r in rows]
    movements = frappe.get_all(
        REGISTER,
        filters={"issue_line": ["in", lines], "posting_date": ["<=", getdate(at)]},
        fields=[
            "issue_line",
            "direction",
            "posting_date",
            "posting_time",
            "writeoff_method",
            "useful_life_months",
            "months_done",
            "income_expense_item",
        ],
        order_by="posting_date asc, posting_time asc, creation asc",
    )
    info = {}
    for m in movements:
        lot = info.setdefault(m.issue_line, {"issue_date": None, "months_done": 0})
        if m.direction == "receipt" and lot["issue_date"] is None:
            lot["issue_date"] = m.posting_date
            lot["issue_time"] = m.posting_time
            for f in ("writeoff_method", "useful_life_months", "income_expense_item"):
                lot[f] = m.get(f)
        lot["months_done"] = max(lot["months_done"], m.months_done or 0)
    for r in rows:
        lot = info.get(r["issue_line"], {})
        r.update(
            issue_date=lot.get("issue_date"),
            issue_time=lot.get("issue_time"),
            writeoff_method=lot.get("writeoff_method"),
            useful_life_months=lot.get("useful_life_months"),
            months_done=lot.get("months_done", 0),
            income_expense_item=lot.get("income_expense_item"),
        )
    rows.sort(key=lambda r: (r["issue_date"] is None, r["issue_date"], str(r["issue_time"] or ""), r["issue_line"]))
    return rows


def holder_lots(organization, item=None, employee=None, department=None, at=None):
    """Lots of a holder (employee or department) on the end of day `at` by issue date: the oldest first (FIFO).

    Returned and written off by lots in this order. Lots with a zero quantity are not returned.
    """
    filters = {"organization": organization}
    for fieldname, value in (("item", item), ("employee", employee), ("department", department)):
        if value:
            filters[fieldname] = value
    rows = _lots(at=at, filters=filters)
    if employee:
        rows = [r for r in rows if r.get("employee") == employee]
    elif department:
        rows = [r for r in rows if not r.get("employee") and r.get("department") == department]
    return rows


def even_lots(month_end, organization=None):
    """Lots of the method «Рівномірно» with `unexpensed` > 0 on the end of the month (the monthly write-off)."""
    filters = {"organization": organization} if organization else None
    rows = _lots(at=month_end, filters=filters, only_positive="unexpensed")
    return [r for r in rows if r.get("writeoff_method") == "even"]


def holder_balances(at=None, organization=None, item=None):
    """Balances on the end of day `at` by employees and departments (the report)."""
    filters = {k: v for k, v in (("organization", organization), ("item", item)) if v}
    rows = balances(at=at, filters=filters, group_by=["organization", "employee", "department", "item"])
    return [r for r in rows if any(flt(r.get(f)) for f in RESOURCES)]
