# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

import frappe

ALLOWED_ROLES = {
    "Administrator",
    "System Manager",
    "Адміністратор",
    "Планувальник виробництва",
    "Керівник виробництва",
    "Закупівельник",
}

# Filters of docs/виробництво/потреби-в-матеріалах.md (section "Параметри").
PARAMETERS = [
    {"fieldname": "organization", "label": "Організація", "fieldtype": "Link", "options": "Organization", "reqd": 1},
    {"fieldname": "period", "label": "Період потреби", "fieldtype": "Period", "reqd": 1},
    {"fieldname": "orders", "label": "Замовлення на виробництво", "fieldtype": "Table", "options": "Production Order"},
    {"fieldname": "warehouses", "label": "Склади", "fieldtype": "Table", "options": "Business Unit"},
    {
        "fieldname": "consider",
        "label": "Врахувати",
        "fieldtype": "Check set",
        "options": ["Наявні залишки", "Резерви", "Очікувані надходження від постачальників", "Мінімальний запас"],
    },
]

# Result table "Потреби"; all columns except `selected` are read-only.
RESULT_COLUMNS = [
    {"fieldname": "item", "label": "Матеріал", "fieldtype": "Link", "options": "Item"},
    {"fieldname": "item_variant", "label": "Характеристика", "fieldtype": "Link", "options": "Item Variant"},
    {"fieldname": "warehouse", "label": "Склад", "fieldtype": "Link", "options": "Business Unit"},
    {"fieldname": "uom", "label": "Одиниця", "fieldtype": "Link", "options": "UOM"},
    {"fieldname": "required", "label": "Потреба", "fieldtype": "Float", "precision": 3},
    {"fieldname": "on_hand", "label": "Наявно", "fieldtype": "Float", "precision": 3},
    {"fieldname": "reserved", "label": "Зарезервовано", "fieldtype": "Float", "precision": 3},
    {"fieldname": "expected", "label": "Очікується", "fieldtype": "Float", "precision": 3},
    {"fieldname": "deficit", "label": "Бракує", "fieldtype": "Float", "precision": 3},
    {"fieldname": "orders_list", "label": "Замовлення", "fieldtype": "Small Text"},
    {"fieldname": "selected", "label": "Вибрати", "fieldtype": "Check", "read_only": 0},
]

ACTIONS = [
    {"name": "reserve", "label": "Зарезервувати"},
    {"name": "order_suppliers", "label": "Замовити постачальникам"},
    {"name": "print", "label": "Специфікація потреби", "print_format": "production_requirements_print"},
]


@frappe.whitelist()
def get_layout() -> dict:
    """Return the static structure of the page; reads and writes nothing."""
    if frappe.session.user != "Administrator" and not ALLOWED_ROLES.intersection(frappe.get_roles()):
        frappe.throw("Недостатньо прав для відкриття сторінки", frappe.PermissionError)
    return {
        "parameters": [dict(p) for p in PARAMETERS],
        "columns": [dict(c, read_only=0 if c["fieldname"] == "selected" else 1) for c in RESULT_COLUMNS],
        "actions": [dict(a) for a in ACTIONS],
    }
