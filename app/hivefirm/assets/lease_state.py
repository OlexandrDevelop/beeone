# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""State of the property received on operating lease: receipts and returns of a lease form pairs by date (MAI-025).

Source of truth: docs/майно/повернення-з-оренди.md (section «Алгоритми»). Only posted documents count.
"""

import frappe
from frappe.utils import add_months, get_first_day, get_last_day, getdate

RECEIPT = "Leased Asset Receipt"
RETURN = "Leased Asset Return"
ACCRUAL = "Rent Accrual"
OPERATING = "operating"
MONTHS = (
    "січень", "лютий", "березень", "квітень", "травень", "червень",
    "липень", "серпень", "вересень", "жовтень", "листопад", "грудень",
)


def month_label(day) -> str:
    day = getdate(day)
    return f"{MONTHS[day.month - 1]} {day.year}"


def _posted(doctype, lease, fields):
    return frappe.get_all(
        doctype,
        filters={"lease": lease, "docstatus": 1},
        fields=fields + ["name", "posting_date", "posting_time", "creation"],
        ignore_permissions=True,
    )


def _key(row):
    return (getdate(row.posting_date), str(row.posting_time or ""), row.creation, row.name)


def events(lease, exclude=None) -> list:
    """Posted receipts and returns of the lease in the order of dates: [(kind, row)]."""
    rows = [("receipt", r) for r in _posted(RECEIPT, lease, ["amount"])]
    rows += [("return", r) for r in _posted(RETURN, lease, ["amount"])]
    rows = [(kind, r) for kind, r in rows if r.name != exclude]
    # a receipt goes before a return of the same moment
    rows.sort(key=lambda e: (_key(e[1])[:2], e[0] == "return", _key(e[1])[2:]))
    return rows


def open_receipt(lease, on_date=None, exclude=None):
    """The last receipt without a return (as of `on_date`, inclusive; the whole history when empty), or None."""
    limit = getdate(on_date) if on_date else None
    opened = None
    for kind, row in events(lease, exclude):
        if limit and getdate(row.posting_date) > limit:
            break
        opened = row if kind == "receipt" else None
    return opened


def leases_with_open_receipt(organization=None) -> list:
    """Names of operating leases (of the organization) whose property is received and not returned."""
    filters = {"lease_kind": OPERATING}
    if organization:
        filters["organization"] = organization
    names = frappe.get_all(
        "Lease Agreement", filters=filters, pluck="name", ignore_permissions=True
    )
    return [n for n in names if open_receipt(n)]


def accrual_after(lease, day, exclude=None):
    """The earliest posted rent accrual of the lease for a month after the month of `day`, or None."""
    border = get_last_day(getdate(day))
    rows = frappe.db.sql(
        """select a.name, a.posting_date from "tabRent Accrual" a
        join "tabRent Accrual Row" r on r.parent = a.name and r.parenttype = 'Rent Accrual'
        where r.lease = %s and a.docstatus = 1 and a.posting_date > %s and a.name != %s
        order by a.posting_date, a.name limit 1""",
        (lease, border, exclude or ""),
        as_dict=True,
    )
    return rows[0] if rows else None


def receipt_after(lease, moment_date, moment_time, exclude=None):
    """The first posted receipt of the lease after the given moment, or None."""
    after = (getdate(moment_date), str(moment_time or ""))
    for kind, row in events(lease, exclude):
        if kind == "receipt" and _key(row)[:2] > after:
            return row
    return None


def rented_days(lease, day, end_date=None, exclude=None) -> int:
    """A1 step 1: days of the month of `day` the property was on lease (receipt..return inclusive), up to `end_date`."""
    first, last = get_first_day(getdate(day)), get_last_day(getdate(day))
    if end_date and getdate(end_date) < last:
        last = getdate(end_date)
    covered = set()
    start = None
    for kind, row in events(lease, exclude):
        when = getdate(row.posting_date)
        if kind == "receipt":
            if start is None:
                start = when
        elif start is not None:
            covered.update(_span(start, when, first, last))
            start = None
    if start is not None:
        covered.update(_span(start, last, first, last))
    return len(covered)


def _span(begin, finish, first, last):
    begin, finish = max(begin, first), min(finish, last)
    return [begin.toordinal() + i for i in range((finish - begin).days + 1)] if begin <= finish else []


def accrued_in_month(lease, day, organization=None, exclude=None):
    """Name of the posted rent accrual that already has the lease for the month of `day`, or None."""
    first, last = get_first_day(getdate(day)), get_last_day(getdate(day))
    rows = frappe.db.sql(
        """select a.name from "tabRent Accrual" a
        join "tabRent Accrual Row" r on r.parent = a.name and r.parenttype = 'Rent Accrual'
        where r.lease = %s and a.docstatus = 1 and a.posting_date between %s and %s and a.name != %s
        order by a.posting_date, a.name limit 1""",
        (lease, first, last, exclude or ""),
        as_dict=True,
    )
    return rows[0].name if rows else None


def leases_to_accrue(organization, day, exclude=None) -> list:
    """Operating leases of the organization with property on lease at least a day of the month and no accrual for it."""
    filters = {"lease_kind": OPERATING, "deletion_mark": 0}
    if organization:
        filters["organization"] = organization
    result = []
    for row in frappe.get_all(
        "Lease Agreement", filters=filters, fields=["name", "end_date"], order_by="name", ignore_permissions=True
    ):
        if rented_days(row.name, day, row.end_date) and not accrued_in_month(row.name, day, exclude=exclude):
            result.append(row.name)
    return result
