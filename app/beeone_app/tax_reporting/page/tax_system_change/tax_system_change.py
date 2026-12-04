# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

import frappe

ALLOWED_ROLES = {"Administrator", "Адміністратор", "Головний бухгалтер", "Керівник"}

# Parameters of the wizard in the order of docs/звітність/зміна-системи-оподаткування.md.
PARAMETERS = [
    {"fieldname": "organization", "label": "Організація", "fieldtype": "Link", "options": "Organization", "reqd": 1},
    {"fieldname": "effective_date", "label": "Дата зміни", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "new_tax_system", "label": "Нова система оподаткування", "fieldtype": "Select", "reqd": 1},
    {"fieldname": "new_vat_payer", "label": "Платник ПДВ (нова політика)", "fieldtype": "Check", "reqd": 0},
    {"fieldname": "single_tax_rate", "label": "Ставка ЄП, %", "fieldtype": "Float", "reqd": 0},
    {"fieldname": "reason", "label": "Підстава", "fieldtype": "Small Text", "reqd": 1},
    {"fieldname": "apply_options", "label": "Дії після зміни", "fieldtype": "MultiCheck", "reqd": 0},
]

APPLY_OPTIONS = [
    "Створити заготовки заключних звітів",
    "Переключити книгу обліку",
    "Оновити календар",
    "Сповістити відповідальних",
]

# Read-only table «Наслідки» (effects).
EFFECTS_COLUMNS = [
    {"fieldname": "object", "label": "Об'єкт", "fieldtype": "Data", "length": 100, "reqd": 1},
    {"fieldname": "change", "label": "Що зміниться", "fieldtype": "Data", "length": 250, "reqd": 1},
    {"fieldname": "blocking", "label": "Блокує", "fieldtype": "Check", "reqd": 0},
]


@frappe.whitelist()
def get_layout() -> dict:
    """Return the static structure of the wizard; reads and writes nothing."""
    if frappe.session.user != "Administrator" and not ALLOWED_ROLES.intersection(frappe.get_roles()):
        frappe.throw("Недостатньо прав для відкриття сторінки", frappe.PermissionError)
    return {
        "parameters": [dict(p) for p in PARAMETERS],
        "apply_options": list(APPLY_OPTIONS),
        "effects_columns": [dict(c) for c in EFFECTS_COLUMNS],
    }
