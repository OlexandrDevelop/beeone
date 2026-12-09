# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Rates of ПДФО, військовий збір and ЄСВ corrected by hand in the HR order (table «Утримання і внески» of «Hire
Transfer Dismissal»): payroll takes such a rate instead of the rate of the kind; bases and other rules stay."""

from decimal import Decimal

import frappe


def manual_rate(employee, kind, period):
    """Rate (Decimal) of `kind` corrected by hand for the employee in the latest posted hire / transfer order whose
    effective date is not after the last day of the month of `period`, or None when that order keeps the automatic
    rate (a later order without a correction cancels an earlier one)."""
    if not employee or not kind:
        return None
    last_day = frappe.utils.get_last_day(frappe.utils.getdate(period))
    orders = frappe.db.sql(
        """select h.name from `tabHire Transfer Dismissal` h
        join `tabHire Transfer Dismissal Employee` e
            on e.parent = h.name and e.parenttype = 'Hire Transfer Dismissal' and e.parentfield = 'employees'
        where h.docstatus = 1 and h.operation_kind in ('hire', 'transfer') and e.employee = %(employee)s
            and coalesce(e.effective_date, h.posting_date) <= %(last_day)s
        order by coalesce(e.effective_date, h.posting_date) desc, h.posting_date desc, h.posting_time desc,
            h.creation desc
        limit 1""",
        {"employee": employee, "last_day": last_day},
    )
    if not orders:
        return None
    rows = frappe.get_all(
        "Hire Transfer Dismissal Withholding",
        filters={"parent": orders[0][0], "parenttype": "Hire Transfer Dismissal", "parentfield": "withholdings",
                 "employee": employee, "earning_kind": kind, "is_manual": 1},
        fields=["rate_percent"],
        limit=1,
    )
    return Decimal(str(frappe.utils.flt(rows[0].rate_percent))) if rows else None
