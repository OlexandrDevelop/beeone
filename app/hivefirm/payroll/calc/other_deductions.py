# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Planned deductions of an employee (ZAR-062).

Source: docs/зарплата/планові-нарахування.md, docs/зарплата/нарахування-зарплати.md (ТЧ «Утримання»).
"""

import frappe

PLANNED_METHODS = ("fixed", "percent_of_base")


def planned_deductions(employee, date):
    """Active planned records of the employee valid at the date whose kind is a deduction of the method
    «fixed» or «percent_of_base»: a list of dicts (earning_kind, calc_method, amount, percent)."""
    if not (employee and date):
        return []
    end = frappe.utils.getdate(date)
    records = frappe.get_all(
        "Planned Earnings",
        filters={"employee": employee, "period": ["<=", end]},
        fields=["earning_kind", "is_active", "amount", "percent"],
        order_by="period desc, creation desc",
        limit_page_length=0,
    )
    result, seen = [], set()
    for record in records:
        if record.earning_kind in seen:
            continue
        seen.add(record.earning_kind)  # the latest record of the kind decides
        if not record.is_active:
            continue
        kind = frappe.db.get_value(
            "Earning Deduction Kind", record.earning_kind, ["earning_class", "calc_method"], as_dict=True
        )
        if not kind or kind.earning_class != "deduction" or kind.calc_method not in PLANNED_METHODS:
            continue
        result.append(
            {
                "earning_kind": record.earning_kind,
                "calc_method": kind.calc_method,
                "amount": record.amount,
                "percent": record.percent,
            }
        )
    return result
