"""Additive schema and predefined kind; conflicting data is preserved and reported."""

import frappe


def execute():
    for module, name in (
        ("payroll", "writ_of_execution"),
        ("payroll", "payroll_accrual_deduction"),
        ("money", "payment_order"),
    ):
        frappe.reload_doc(module, "doctype", name)
    kind = frappe.db.get_value(
        "Earning Deduction Kind",
        "writ_deduction",
        ["earning_class", "calc_method", "is_predefined"],
        as_dict=True,
    )
    if kind and (
        kind.earning_class != "deduction"
        or kind.calc_method != "manual"
        or not kind.is_predefined
    ):
        frappe.throw("T-2584: conflicting writ_deduction kind; existing data preserved")
    from beeone_app.payroll.setup.earning_kinds import ensure_predefined_kinds

    ensure_predefined_kinds()
