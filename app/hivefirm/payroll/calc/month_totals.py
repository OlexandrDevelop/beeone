# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Posted totals of an employee for a pay month from «Payroll Register» (ZAR-057).

Source: docs/зарплата/нарахування-зарплати.md (Алгоритми › А5, наростаючий підсумок за місяць).
"""

from decimal import Decimal

import frappe

REGISTER = "Payroll Register"
KEYS = ("taxable", "ssc_base", "pit", "military_levy", "ssc", "ssc_base_effective", "min_wage_base", "min_wage_topup")
MIN_WAGE_TOPUP = "min_wage_topup"
WITHHELD_KINDS = {"pit": "pit", "military_levy": "military_levy"}
CONTRIBUTION_KINDS = {"ssc": "ssc"}


def posted_month_totals(organization, employee, pay_period, exclude_document=None):
    """Decimal totals of the month by the register: taxable / ssc_base accruals, withheld pit and military_levy, ssc and its effective base (ssc_base_effective),
    the accruals compared with the minimum wage (min_wage_base) and the minimum wage top-up (min_wage_topup, T-2597).

    Storno movements are stored with a minus sign and are summed with it; the movements of
    `exclude_document` (the registrar) are left out, and so are the documents posted not earlier than it
    (by posting date, time and name, as `following_documents` orders them)."""
    month = frappe.utils.get_first_day(frappe.utils.getdate(pay_period))
    conditions = ["r.organization = %(organization)s", "r.employee = %(employee)s", "r.pay_period = %(month)s"]
    values = {"organization": organization, "employee": employee, "month": month}
    if exclude_document:
        conditions.append("(r.registrar is null or r.registrar != %(exclude)s)")
        values["exclude"] = exclude_document
        current = frappe.db.get_value("Payroll Accrual", exclude_document, ["posting_date", "posting_time"], as_dict=True)
        if current and current.posting_date:
            # only documents posted earlier: the order of recalc_following (posting date, posting time, name)
            conditions.append(
                "(r.posting_date < %(pdate)s"
                " or (r.posting_date = %(pdate)s and (coalesce(r.posting_time, '00:00:00') < %(ptime)s"
                " or (coalesce(r.posting_time, '00:00:00') = %(ptime)s and r.registrar < %(exclude)s))))"
            )
            values["pdate"] = current.posting_date
            values["ptime"] = str(current.posting_time or "00:00:00")
    rows = frappe.db.sql(
        f"""
        select r.record_kind, r.earning_kind, k.calc_method, k.is_taxable, k.in_ssc_base, k.min_wage_excluded, sum(r.amount) as amount, sum(r.base_amount) as base_amount
        from `tab{REGISTER}` r
        left join `tabEarning Deduction Kind` k on k.name = r.earning_kind
        where {" and ".join(conditions)}
        group by r.record_kind, r.earning_kind, k.calc_method, k.is_taxable, k.in_ssc_base, k.min_wage_excluded
        """,
        values,
        as_dict=True,
    )
    totals = dict.fromkeys(KEYS, Decimal(0))
    for row in rows:
        amount = Decimal(str(row.amount or 0))
        if row.record_kind == "accrued":
            if row.is_taxable:
                totals["taxable"] += amount
            if row.in_ssc_base:
                totals["ssc_base"] += amount
            if row.earning_kind == MIN_WAGE_TOPUP:
                totals["min_wage_topup"] += amount
            elif row.earning_kind and not row.min_wage_excluded:
                totals["min_wage_base"] += amount
        elif row.record_kind == "withheld" and row.earning_kind in WITHHELD_KINDS:
            totals[WITHHELD_KINDS[row.earning_kind]] += amount
        elif row.record_kind == "employer_contribution" and row.calc_method == "ssc":
            totals["ssc"] += amount
            totals["ssc_base_effective"] += Decimal(str(row.base_amount or 0))
    return totals
