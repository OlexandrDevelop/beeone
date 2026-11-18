# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

import frappe

ALLOWED_ROLES = {"Administrator", "Адміністратор", "Бухгалтер-обліковець"}

# Steps of the wizard in the order of docs/компанія/помічник-введення-залишків.md.
STEPS = [
    {"fieldname": "balance_date", "label": "Дата введення залишків"},
    {"fieldname": "organization", "label": "Організація"},
    {"fieldname": "inventory", "label": "Запаси", "option": None},
    {"fieldname": "cash", "label": "Грошові кошти", "option": None},
    {"fieldname": "customers", "label": "Розрахунки з покупцями", "option": None},
    {"fieldname": "suppliers", "label": "Розрахунки з постачальниками", "option": None},
    {"fieldname": "advance_holders", "label": "Підзвітні особи", "option": "use_advance_holders"},
    {"fieldname": "payroll", "label": "Розрахунки з персоналом", "option": "use_payroll"},
    {"fieldname": "fixed_assets", "label": "Майно", "option": "use_fixed_assets"},
    {"fieldname": "summary", "label": "Підсумок і контроль балансу"},
]


@frappe.whitelist()
def get_layout() -> dict:
    """Return the static structure of the wizard; reads and writes nothing."""
    if frappe.session.user != "Administrator" and not ALLOWED_ROLES.intersection(frappe.get_roles()):
        frappe.throw("Недостатньо прав для відкриття сторінки", frappe.PermissionError)
    return {"steps": [dict(s) for s in STEPS]}
