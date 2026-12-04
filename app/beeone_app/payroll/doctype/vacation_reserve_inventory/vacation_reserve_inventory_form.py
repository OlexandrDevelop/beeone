# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Vacation Reserve Inventory: behaviour of the header and the rows, checks on write (ZAR-099).

Source: docs/зарплата/інвентаризація-резерву-відпусток.md (Поведінка полів; Перевірки при записі і проведенні).
The write and post checks themselves live in the controller (`_check_date`, `_check_organization`, `_check_ssc_rate`,
`_check_rows`, `before_submit`); here are the handlers of the form that keep the totals and the defaults current.
"""

import frappe
from frappe.utils import getdate

from beeone_app.core.forms import on_change, on_copy, on_create
from beeone_app.payroll.doctype.vacation_reserve_inventory.vacation_reserve_inventory import (
    DOCTYPE,
    settings_ssc_rate,
    unused_days,
    year_end,
)
from beeone_app.payroll.formdoc import set_value

TABLE = "rows"


def _user_organization():
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    from beeone_app.company.settings import DOCTYPE as SETTINGS, get_setting

    return get_setting("default_organization") if frappe.get_meta(SETTINGS).has_field("default_organization") else None


def _row_value(row, field):
    return row.get(field) if hasattr(row, "get") else getattr(row, field, None)


def _recalculate(doc):
    """Row amounts, total, balance of 471 without this document and the delta."""
    from beeone_app.payroll.doctype.vacation_reserve_inventory.vacation_reserve_inventory import (
        VacationReserveInventory,
    )

    VacationReserveInventory.recalculate(doc)


# ---------------------------------------------------------------- creation and copy


@on_create(DOCTYPE)
def on_create_inventory(doc):
    doc.posting_date = year_end()
    doc.posting_time = frappe.utils.nowtime()
    doc.organization = _user_organization()
    doc.ssc_rate = settings_ssc_rate(doc.organization)
    doc.owner = frappe.session.user
    doc.comment = None
    doc.required_amount = doc.current_balance = doc.delta = 0
    set_value(doc, TABLE, [])


@on_copy(DOCTYPE)
def on_copy_inventory(doc, source):
    """The number is new, the date is 31 December of the current year, the totals are counted again."""
    doc.posting_date = year_end()
    doc.posting_time = frappe.utils.nowtime()
    doc.owner = None
    _recalculate(doc)


# ---------------------------------------------------------------- header changes


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    """`current_balance` and `delta` are counted for the new date."""
    if row is not None:
        return
    _recalculate(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """The rows are cleared, `ssc_rate` comes from the reserve settings of the organization."""
    if row is not None:
        return
    set_value(doc, TABLE, [])
    doc.ssc_rate = settings_ssc_rate(doc.get("organization"))
    _recalculate(doc)


@on_change(DOCTYPE, "ssc_rate")
def on_change_ssc_rate(doc, row=None):
    """`required_amount` of all the rows is counted again."""
    if row is not None:
        return
    _recalculate(doc)


# ---------------------------------------------------------------- rows


@on_change(DOCTYPE, "rows.employee")
def on_change_employee(doc, row=None):
    """The days and the average daily pay of a picked employee are counted by the date of the document."""
    employee = _row_value(row, "employee") if row is not None else None
    if employee and doc.get("organization"):
        from beeone_app.payroll import average_pay

        on_date = getdate(doc.get("posting_date") or year_end())
        row.unused_days = float(unused_days(employee, doc.organization, on_date))
        row.average_daily_pay = float(average_pay.average_daily_pay(employee, doc.organization, on_date))
    _recalculate(doc)


@on_change(DOCTYPE, "rows.unused_days")
def on_change_unused_days(doc, row=None):
    _recalculate(doc)


@on_change(DOCTYPE, "rows.average_daily_pay")
def on_change_average_daily_pay(doc, row=None):
    _recalculate(doc)
