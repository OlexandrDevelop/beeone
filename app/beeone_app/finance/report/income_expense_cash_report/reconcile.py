"""FIN-325 reconciliation of Income Expense Cash Report with Cash Flow.

Compares total income for the period with customer payment cash flow excluding VAT
from Cash Flow Report / Cash Balance register. Tolerance: 0.01.
"""

import json

import frappe
from frappe import _
from frappe.utils import flt, getdate

from beeone_app.finance.report.income_expense_cash_report.income_expense_cash_report import (
    ROLES,
    cash_organizations,
)

TOLERANCE = 0.01


def _check_access():
    if frappe.session.user == "Administrator":
        return
    if not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_("Not permitted"), frappe.PermissionError)


def _customer_receipt_items():
    """Cash Flow Items representing customer payments/receipts."""
    items = set()
    for row in frappe.get_all(
        "Cash Flow Item",
        filters={"predefined_id": ["in", ["customer_receipts", "acquiring"]]},
        pluck="name",
    ):
        items.add(row)
    for row in frappe.get_all(
        "Cash Flow Item",
        filters={"title": ["in", ["Оплата від покупців", "Надходження від покупців", "Оплата покупця"]]},
        pluck="name",
    ):
        items.add(row)
    try:
        from beeone_app.money.report.cash_flow_report.cash_flow_report import expand_item_group

        expanded = set()
        for i in items:
            expanded.update(expand_item_group(i))
        return expanded or items
    except Exception:
        return items


def _income_total(period_from, period_to, organization=None):
    """Sum of income in Income Expense Cash Basis register for the period."""
    conditions = ["posting_date between %(period_from)s and %(period_to)s"]
    values = {"period_from": period_from, "period_to": period_to}

    if organization:
        conditions.append("organization = %(organization)s")
        values["organization"] = organization
    else:
        allowed = cash_organizations(period_to)
        if allowed:
            conditions.append("organization in %(organizations)s")
            values["organizations"] = tuple(allowed)

    res = frappe.db.sql(
        f"""
        select coalesce(sum(income), 0)
        from `tabIncome Expense Cash Basis`
        where {" and ".join(conditions)}
        """,
        values,
    )
    return flt(res[0][0] if res else 0.0, 2)


def _find_receipt_vat(period_from, period_to, organization=None):
    """Find VAT total on customer receipts in the period and organization from posted documents."""
    total_vat = 0.0

    # 1. Bank Receipt Payment Details
    br_conditions = ["p.docstatus = 1", "p.posting_date between %(period_from)s and %(period_to)s"]
    br_values = {"period_from": period_from, "period_to": period_to}
    if organization:
        br_conditions.append("p.organization = %(organization)s")
        br_values["organization"] = organization
    try:
        res = frappe.db.sql(
            f"""
            select coalesce(sum(d.vat_amount), 0)
            from `tabBank Receipt Payment Detail` d
            join `tabBank Receipt` p on d.parent = p.name
            where {" and ".join(br_conditions)}
            """,
            br_values,
        )
        if res and res[0][0]:
            total_vat += flt(res[0][0], 2)
    except Exception:
        pass

    # 2. Cash Receipt Payment Details
    cr_conditions = ["p.docstatus = 1", "p.posting_date between %(period_from)s and %(period_to)s"]
    cr_values = {"period_from": period_from, "period_to": period_to}
    if organization:
        cr_conditions.append("p.organization = %(organization)s")
        cr_values["organization"] = organization
    try:
        res = frappe.db.sql(
            f"""
            select coalesce(sum(d.vat_amount), 0)
            from `tabCash Receipt Payment Detail` d
            join `tabCash Receipt` p on d.parent = p.name
            where {" and ".join(cr_conditions)}
            """,
            cr_values,
        )
        if res and res[0][0]:
            total_vat += flt(res[0][0], 2)
    except Exception:
        pass

    # 3. Card Payment
    cp_conditions = ["docstatus = 1", "posting_date between %(period_from)s and %(period_to)s"]
    cp_values = {"period_from": period_from, "period_to": period_to}
    if organization:
        cp_conditions.append("organization = %(organization)s")
        cp_values["organization"] = organization
    try:
        res = frappe.db.sql(
            f"""
            select coalesce(sum(total_vat), 0)
            from `tabCard Payment`
            where {" and ".join(cp_conditions)}
            """,
            cp_values,
        )
        if res and res[0][0]:
            total_vat += flt(res[0][0], 2)
    except Exception:
        pass

    return round(total_vat, 2)


def _customer_cash_flow_total(period_from, period_to, organization=None):
    """Total receipts from customers in Cash Balance register for the period."""
    conditions = [
        "posting_date between %(period_from)s and %(period_to)s",
        "direction = 'receipt'",
    ]
    values = {"period_from": period_from, "period_to": period_to}

    if organization:
        conditions.append("organization = %(organization)s")
        values["organization"] = organization

    customer_items = _customer_receipt_items()
    if customer_items:
        items_conditions = conditions + ["cash_flow_item in %(items)s"]
        items_values = dict(values, items=tuple(customer_items))
        res = frappe.db.sql(
            f"""
            select coalesce(sum(amount), 0)
            from `tabCash Balance`
            where {" and ".join(items_conditions)}
            """,
            items_values,
        )
        amount = flt(res[0][0] if res else 0.0, 2)
        if amount > 0:
            return amount

    # Exclude internal transfers and opening balances
    excluded_items = set()
    for row in frappe.get_all(
        "Cash Flow Item",
        filters={"predefined_id": ["in", ["transfer", "opening_balance"]]},
        pluck="name",
    ):
        excluded_items.add(row)

    if excluded_items:
        conditions.append("(cash_flow_item is null or cash_flow_item not in %(excluded)s)")
        values["excluded"] = tuple(excluded_items)

    res = frappe.db.sql(
        f"""
        select coalesce(sum(amount), 0)
        from `tabCash Balance`
        where {" and ".join(conditions)}
        """,
        values,
    )
    return flt(res[0][0] if res else 0.0, 2)


@frappe.whitelist()
def reconcile(period_from=None, period_to=None, organization=None, vat_total=0, vat=0, **kwargs):
    """Compare income with customer payment cash flow excluding VAT.

    Returns: {income_report, income_cash_flow, diff}.
    Tolerance: 0.01.
    """
    _check_access()

    if isinstance(period_from, str) and (period_from.startswith("{") or "period_from" in period_from):
        try:
            period_from = json.loads(period_from)
        except Exception:
            pass

    if isinstance(period_from, dict):
        d = period_from
        period_to = d.get("period_to")
        organization = d.get("organization") or organization
        vat_total = d.get("vat_total") or d.get("vat") or vat_total
        period_from = d.get("period_from")

    period_from = getdate(period_from)
    period_to = getdate(period_to)

    income_report = _income_total(period_from, period_to, organization)
    raw_cash_flow = _customer_cash_flow_total(period_from, period_to, organization)

    vat_amt = flt(vat_total or vat or kwargs.get("vat_amount") or 0, 2)
    if not vat_amt:
        vat_amt = _find_receipt_vat(period_from, period_to, organization)

    income_cash_flow = flt(raw_cash_flow - vat_amt, 2)

    diff = flt(abs(income_report - income_cash_flow), 2)
    if diff <= TOLERANCE:
        diff = 0.00

    return {
        "income_report": flt(income_report, 2),
        "income_cash_flow": flt(income_cash_flow, 2),
        "diff": flt(diff, 2),
    }


@frappe.whitelist()
def check_ytd(year=None, organization=None, filters=None):
    """Check: ytd of the last period of the year equals the year total (FIN-323)."""
    _check_access()
    from beeone_app.finance.report.income_expense_cash_report.calc import calculate

    if isinstance(filters, str):
        try:
            filters = json.loads(filters)
        except Exception:
            pass
    filters = frappe._dict(filters or {})

    if not year:
        year = getdate(filters.get("period_to") or filters.get("period_from") or frappe.utils.nowdate()).year
    else:
        year = int(year)

    report_filters = frappe._dict(
        period_from=f"{year}-01-01",
        period_to=f"{year}-12-31",
        periodicity="month",
        cumulative_ytd=1,
        organization=organization or filters.get("organization"),
    )
    rows = calculate(report_filters)
    income_row = next((r for r in rows if r.get("type") == "income" and r.get("is_total")), None)
    if not income_row:
        return {"ok": True, "diff": 0.0}

    total_year = flt(income_row.get("total"), 2)
    ytd_dec = flt(income_row.get(f"ytd_{year}-12") or income_row.get("ytd"), 2)
    diff = flt(abs(total_year - ytd_dec), 2)
    return {
        "ok": diff <= TOLERANCE,
        "year_total": total_year,
        "ytd_last_period": ytd_dec,
        "diff": diff if diff > TOLERANCE else 0.00,
    }
