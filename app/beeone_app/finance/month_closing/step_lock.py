# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Month closing step «Блокування періоду» (А8): `Period Lock.lock_date` of the organization = the last day of the month.

The cancel of the step returns the date to the end of the previous month when the lock is still the one the closing set.
"""

import frappe
from frappe import _
from frappe.beeone.period_closure import locked_date, set_lock_date
from frappe.utils import add_days, getdate

from beeone_app.finance.month_closing import StepResult


def _lock(doc):
    return frappe.db.get_value(
        "Period Lock", {"organization": doc.organization}, ["name", "lock_date"], as_dict=True, order_by="lock_date desc"
    )


def run_lock(doc) -> StepResult:
    target = getdate(doc.lock_date_target)
    existing = _lock(doc)
    if existing:
        value = locked_date(existing.lock_date, target)
        if getdate(existing.lock_date) != value:
            set_lock_date("Period Lock", existing.name, "lock_date", value)
    else:
        frappe.get_doc(
            {"doctype": "Period Lock", "organization_type": "Organization", "organization": doc.organization, "lock_date": target}
        ).insert(ignore_permissions=True)
    return StepResult("done", [_("Дату заборони встановлено: {0}").format(target.strftime("%d.%m.%Y"))])


def cancel_lock(doc) -> None:
    existing = _lock(doc)
    if existing and getdate(existing.lock_date) == getdate(doc.lock_date_target):
        set_lock_date("Period Lock", existing.name, "lock_date", add_days(getdate(doc.period_month), -1))
