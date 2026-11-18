# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

import frappe

ALLOWED_ROLES = {"Administrator", "Закупівельник", "Керівник"}

# Parameters in the order of docs/закупівлі/формування-замовлень.md.
PARAMETERS = [
    {"fieldname": "organization", "label": "Організація", "fieldtype": "Link", "options": "Organization", "reqd": 1},
    {"fieldname": "warehouse", "label": "Склад", "fieldtype": "Link", "options": "Business Unit", "reqd": 0},
    {"fieldname": "date_to", "label": "Горизонт планування", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "demand_sources", "label": "Джерела потреби", "fieldtype": "MultiCheck", "reqd": 1},
    {"fieldname": "consider_expected", "label": "Враховувати очікувані надходження", "fieldtype": "Check", "reqd": 0},
    {"fieldname": "item", "label": "Номенклатура / група", "fieldtype": "Table MultiSelect", "options": "Item", "reqd": 0},
    {"fieldname": "default_supplier", "label": "Постачальник за замовчуванням", "fieldtype": "Link", "options": "Counterparty", "reqd": 0},
]

# Demand sources: (label, option that enables it; None = always available).
DEMAND_SOURCES = [
    {"value": "customer_orders", "label": "Замовлення покупців", "option": None, "default": 1},
    {"value": "production_orders", "label": "Замовлення на виробництво", "option": "use_production", "default": 0},
    {"value": "work_orders", "label": "Замовлення-наряди (матеріали)", "option": "use_work_orders", "default": 0},
    {"value": "min_stock", "label": "Мінімальний запас", "option": None, "default": 1},
]

# Result table in the order of the docs; `editable` as in the docs.
RESULT_COLUMNS = [
    {"fieldname": "selected", "label": "Створити", "fieldtype": "Check", "editable": 1},
    {"fieldname": "item", "label": "Номенклатура", "fieldtype": "Link", "options": "Item", "editable": 0},
    {"fieldname": "item_variant", "label": "Характеристика", "fieldtype": "Link", "options": "Item Variant", "editable": 0},
    {"fieldname": "demand_qty", "label": "Потреба", "fieldtype": "Float", "precision": 3, "editable": 0},
    {"fieldname": "free_qty", "label": "Вільний залишок", "fieldtype": "Float", "precision": 3, "editable": 0},
    {"fieldname": "expected_qty", "label": "Очікується", "fieldtype": "Float", "precision": 3, "editable": 0},
    {"fieldname": "order_qty", "label": "До замовлення", "fieldtype": "Float", "precision": 3, "editable": 1},
    {"fieldname": "uom", "label": "Одиниця виміру", "fieldtype": "Link", "options": "UOM", "editable": 1},
    {"fieldname": "counterparty", "label": "Постачальник", "fieldtype": "Link", "options": "Counterparty", "editable": 1},
    {"fieldname": "price", "label": "Ціна", "fieldtype": "Currency", "precision": 2, "editable": 1},
    {"fieldname": "receipt_date", "label": "Дата отримання", "fieldtype": "Date", "editable": 1},
]

BUTTONS = [{"action": "calculate", "label": "Розрахувати"}, {"action": "create_orders", "label": "Створити замовлення"}]


@frappe.whitelist()
def get_layout() -> dict:
    """Return the static structure of the page; reads and writes nothing."""
    if frappe.session.user != "Administrator" and not ALLOWED_ROLES.intersection(frappe.get_roles()):
        frappe.throw("Недостатньо прав для відкриття сторінки", frappe.PermissionError)
    return {
        "parameters": [dict(p) for p in PARAMETERS],
        "demand_sources": [dict(s) for s in DEMAND_SOURCES],
        "columns": [dict(c) for c in RESULT_COLUMNS],
        "buttons": [dict(b) for b in BUTTONS],
    }
