# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Lease Interest Accrual: defaults, field reactions and choices of the header (MAI-033).

Source of truth: docs/майно/нарахування-за-фінансовою-орендою.md (Поведінка полів; Алгоритми).
The interest is taken from the payment schedule of the lease (A1 of the lease agreement) and is never recalculated here;
it is accrued monthly (T-2824): the interest of a schedule period is split between the month ends inside the period in
proportion to the days, the last accrual of the period (the payment date) brings the sum to the interest of the schedule row.
"""

import frappe
from frappe.utils import add_months, flt, get_last_day, getdate

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_create

DOCTYPE = "Lease Interest Accrual"
LEASE = "Lease Agreement"
RECEIPT = "Leased Asset Receipt"
FINANCE = "finance"
INTEREST_ITEM = "loan_interest"
MAIN_BUSINESS_LINE = "main_activity"


def _get(doc, field, default=None):
    value = doc.get(field, default) if hasattr(doc, "get") else getattr(doc, field, default)
    return default if value is None else value


def _set(doc, field, value):
    if isinstance(doc, dict):
        doc[field] = value
    else:
        doc.set(field, value)


def fmt(day) -> str:
    return getdate(day).strftime("%d.%m.%Y")


def schedule_rows(lease) -> list:
    """Rows of the schedule of the lease sorted by date: [{payment_date, interest}]."""
    if not lease:
        return []
    rows = frappe.get_all(
        "Lease Schedule Row",
        filters={"parent": lease, "parenttype": LEASE},
        fields=["payment_date", "interest"],
        ignore_permissions=True,
    )
    rows = [r for r in rows if r.payment_date]
    rows.sort(key=lambda r: getdate(r.payment_date))
    return rows


def accrual_schedule(lease) -> list[tuple]:
    """[(date, interest)] of the accruals of the lease: the month ends inside every period of the payment schedule and its
    payment date. A period runs from the previous payment date (the start date of the lease for the first one)."""
    if not lease:
        return []
    start = frappe.db.get_value(LEASE, lease, "start_date")
    previous = getdate(start) if start else None
    result = []
    for row in schedule_rows(lease):
        end, interest = getdate(row.payment_date), flt(row.interest, 2)
        days = (end - previous).days if previous else 0
        marks = []
        if days > 0:
            month_end = getdate(get_last_day(previous))
            while month_end < end:
                if month_end > previous:
                    marks.append(month_end)
                month_end = getdate(get_last_day(add_months(month_end, 1)))
        accrued = 0.0
        for mark in marks + [end]:
            total = interest if mark == end else round(interest * (mark - previous).days / days, 2)
            result.append((mark, round(total - accrued, 2)))
            accrued = total
        previous = end
    return result


def accrued_dates(lease, exclude=None) -> set:
    """Accrual dates of the lease with a posted accrual."""
    if not lease:
        return set()
    filters = {"lease": lease, "docstatus": 1}
    if exclude:
        filters["name"] = ["!=", exclude]
    dates = frappe.get_all(DOCTYPE, filters=filters, pluck="schedule_date", ignore_permissions=True)
    return {getdate(d) for d in dates if d}


def first_open_date(lease, exclude=None):
    """The earliest schedule date without a posted accrual, or None."""
    done = accrued_dates(lease, exclude)
    for when, interest in accrual_schedule(lease):
        if when not in done and interest > 0:
            return when
    return None


def interest_on(lease, day) -> float:
    for when, interest in accrual_schedule(lease):
        if when == getdate(day):
            return interest
    return 0.0


def received_leases(organization=None) -> list:
    """Names of the leases with a posted receipt of the property."""
    filters = {"docstatus": 1}
    if organization:
        filters["organization"] = organization
    return list(set(frappe.get_all(RECEIPT, filters=filters, pluck="lease", ignore_permissions=True)))


def _interest_item():
    if not frappe.db.table_exists("Income Expense Item"):
        return None
    return frappe.db.get_value("Income Expense Item", {"predefined_id": INTEREST_ITEM, "deletion_mark": 0})


def _main_business_line():
    if not frappe.db.table_exists("Business Line"):
        return None
    return frappe.db.get_value("Business Line", {"predefined_id": MAIN_BUSINESS_LINE})


def fill_from_schedule(doc):
    """`lease` -> the first open schedule date and its interest; the date of the document follows the schedule date."""
    lease = _get(doc, "lease")
    day = first_open_date(lease, _get(doc, "name")) if lease else None
    _set(doc, "schedule_date", day)
    fill_amount(doc)


def fill_amount(doc):
    day = _get(doc, "schedule_date")
    lease = _get(doc, "lease")
    _set(doc, "amount", interest_on(lease, day) if lease and day else 0)
    if day and getdate(_get(doc, "posting_date") or day) < getdate(day):
        _set(doc, "posting_date", day)
    elif day and not _get(doc, "posting_date"):
        _set(doc, "posting_date", day)


@on_create(DOCTYPE)
def on_create_accrual(doc):
    _set(doc, "lease", None)
    _set(doc, "schedule_date", None)
    _set(doc, "amount", 0)
    _set(doc, "income_expense_item", _interest_item())
    _set(doc, "business_line", _main_business_line())


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """A lease of another organization is cleared."""
    lease = _get(doc, "lease")
    if lease and frappe.db.get_value(LEASE, lease, "organization") != _get(doc, "organization"):
        _set(doc, "lease", None)
        _set(doc, "schedule_date", None)
        _set(doc, "amount", 0)


@on_change(DOCTYPE, "lease")
def on_change_lease(doc, row=None):
    fill_from_schedule(doc)


@on_change(DOCTYPE, "schedule_date")
def on_change_schedule_date(doc, row=None):
    fill_amount(doc)


@choice(DOCTYPE, "lease", message="Договір «{значення}» не є договором фінансової оренди з отриманим майном")
def choose_lease(doc, row=None):
    filters = {"lease_kind": FINANCE, "name": ["in", received_leases(_get(doc, "organization")) or [""]]}
    if _get(doc, "organization"):
        filters["organization"] = _get(doc, "organization")
    return filters


@choice(DOCTYPE, "income_expense_item", message="Стаття «{значення}» не є статтею витрат")
def choose_income_expense_item(doc, row=None):
    return {"item_kind": "expense"}
