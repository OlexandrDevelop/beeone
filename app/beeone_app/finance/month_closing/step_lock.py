# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Month closing step «Блокування періоду» (А8): `Period Lock.lock_date` of the organization = the last day of the month.

The step keeps the lock date it found in `previous_lock_date`; the cancel of the step returns it when the lock is still the
one the closing set (`restored_date` of the platform), a lock changed since then is kept. A lock the step created (there was
none before) is deleted on the cancel.
"""

import frappe
from frappe import _
from frappe.beeone.period_closure import locked_date, restored_date, set_lock_date
from frappe.utils import get_datetime, getdate

from beeone_app.finance.month_closing import StepResult


def _lock(doc):
    return frappe.db.get_value(
        "Period Lock",
        {"organization": doc.organization},
        ["name", "lock_date", "creation"],
        as_dict=True,
        order_by="lock_date desc",
    )


def _keep_previous(doc, value) -> None:
    doc.previous_lock_date = value
    if doc.name and not doc.is_new():
        frappe.db.set_value(doc.doctype, doc.name, "previous_lock_date", value, update_modified=False)


def _created_by_closing(doc, lock) -> bool:
    """The lock record appeared after the closing was created: its step created it (there was no lock before)."""
    return bool(doc.get("creation")) and get_datetime(lock.creation) >= get_datetime(doc.creation)


def run_lock(doc) -> StepResult:
    target = getdate(doc.lock_date_target)
    existing = _lock(doc)
    if existing:
        # a repeated run of the step finds its own lock: the date before the first run stays
        repeated = getdate(existing.lock_date) == target and (doc.get("previous_lock_date") or _created_by_closing(doc, existing))
        if not repeated:
            _keep_previous(doc, existing.lock_date)
        value = locked_date(existing.lock_date, target)
        if getdate(existing.lock_date) != value:
            set_lock_date("Period Lock", existing.name, "lock_date", value)
    else:
        _keep_previous(doc, None)
        frappe.get_doc(
            {"doctype": "Period Lock", "organization_type": "Organization", "organization": doc.organization, "lock_date": target}
        ).insert(ignore_permissions=True)
    return StepResult("done", [_("Дату заборони встановлено: {0}").format(target.strftime("%d.%m.%Y"))])


def _earlier_target(doc):
    """The lock date of the latest earlier posted closing of the organization whose lock step is done: the date before a
    closing that ran before `previous_lock_date` was kept."""
    rows = frappe.db.sql(
        """select c.lock_date_target from `tabMonth Closing` c
        join `tabMonth Closing Step` s on s.parent = c.name and s.parenttype = 'Month Closing'
        where c.organization = %(organization)s and c.docstatus = 1 and c.period_month < %(month)s
        and c.name != %(name)s and s.step = 'lock' and s.step_state = 'done'
        order by c.period_month desc limit 1""",
        {"organization": doc.organization, "month": getdate(doc.period_month), "name": doc.name or ""},
    )
    return rows[0][0] if rows else None


def cancel_lock(doc) -> None:
    """The lock date before the step comes back (never a later month: `restored_date`); a lock changed by somebody since the
    step is kept; a lock the step created is deleted."""
    existing = _lock(doc)
    if not existing:
        return
    previous = doc.get("previous_lock_date")
    if not previous:
        if _created_by_closing(doc, existing):
            # there was no lock before the step: the record it created goes away
            if getdate(existing.lock_date) == getdate(doc.lock_date_target):
                frappe.delete_doc("Period Lock", existing.name, ignore_permissions=True, force=True)
            return
        # a closing run before the date was kept: the lock of the earlier closing
        previous = _earlier_target(doc)
        if not previous:
            return
    value = restored_date(existing.lock_date, previous, doc.lock_date_target)
    if value and getdate(value) != getdate(existing.lock_date):
        set_lock_date("Period Lock", existing.name, "lock_date", value)
    _keep_previous(doc, None)
