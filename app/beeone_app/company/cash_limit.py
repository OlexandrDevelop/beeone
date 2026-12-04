# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Cash balance limit of a cash box (KOM-084)."""

import frappe
from frappe import _
from frappe.utils import add_days, getdate
from beeone_app.core.localization import format_number


def check_cash_limit(cash_box, date, skip_for_salary_days: bool = False) -> str | None:
    """Warning text when the balance at the end of `date` exceeds the cash limit, otherwise None.

    Never raises: the caller shows the text as a warning and does not block posting. The caller
    passes `skip_for_salary_days` when `date` falls on payroll days (the payroll calendar is not ours).
    """
    if skip_for_salary_days or not cash_box or not date:
        return None
    box = frappe.db.get_value("Cash Box", cash_box, ["title", "cash_limit"], as_dict=True)
    limit = (box.cash_limit or 0) if box else 0
    if not box or limit <= 0:
        return None
    # Movements up to the end of the day: strictly before the next date.
    balance = frappe.db.sql(
        """select coalesce(sum(amount_currency), 0) from `tabCash Balance`
        where cash_kind = 'cash' and cash_account = %s and posting_date < %s""",
        (cash_box, add_days(getdate(date), 1)),
    )[0][0]
    if balance <= limit:
        return None
    return _("Залишок каси „{0}“ {1} перевищує ліміт {2}; перевищення потрібно здати в банк").format(
        box.title or cash_box, format_number(balance), format_number(limit)
    )
