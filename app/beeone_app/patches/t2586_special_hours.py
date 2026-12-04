# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Additive, idempotent special-hour migration. Never rename or overwrite existing kinds/references."""

import frappe

KINDS = ("overtime_pay", "night_pay", "holiday_pay")


def execute():
    from beeone_app.payroll.setup.earning_kinds import ensure_predefined_kinds

    # Fail before changing data if a code is already used for an incompatible kind.
    for kind in KINDS:
        row = frappe.db.get_value(
            "Earning Deduction Kind", kind, ["earning_class", "calc_method", "is_taxable", "in_ssc_base"], as_dict=True
        )
        if row and (
            row.earning_class != "accrual" or row.calc_method != "fixed" or not row.is_taxable or not row.in_ssc_base
        ):
            frappe.throw(f"T-2586: conflicting earning kind {kind}; existing data was preserved")
    if any(not frappe.db.exists("Earning Deduction Kind", kind) for kind in KINDS):
        ensure_predefined_kinds()
    # Model sync adds nullable/default columns without replacing documents. Backfill only missing values.
    for field in ("night_hours", "holiday_hours", "holiday_overtime_hours"):
        frappe.db.sql(f'UPDATE "tabTimesheet Day" SET "{field}" = 0 WHERE "{field}" IS NULL')
    frappe.db.sql('UPDATE "tabAccounting Policy" SET night_pay_percent = 20 WHERE night_pay_percent IS NULL')
