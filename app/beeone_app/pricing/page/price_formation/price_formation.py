# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

import frappe

from beeone_app.pricing import enums

ALLOWED_ROLES = {"Administrator", "Менеджер з цін", "Керівник"}

# Parameters in the order of docs/ціноутворення/формування-цін.md.
PARAMETERS = [
    {"fieldname": "method", "label": "Метод", "fieldtype": "Select", "options": enums.options("price_change_method"), "default": enums.default("price_change_method"), "reqd": 1},
    {"fieldname": "target_price_type", "label": "Цільовий вид цін", "fieldtype": "Link", "options": "Price Type", "reqd": 1},
    {"fieldname": "source_price_type", "label": "Вид цін-джерело", "fieldtype": "Link", "options": "Price Type", "reqd": 0, "depends_on_method": ["from_price_type"]},
    {"fieldname": "source_counterparty_price_type", "label": "Вид цін контрагента", "fieldtype": "Link", "options": "Counterparty Price Type", "reqd": 0, "depends_on_method": ["from_counterparty_price"]},
    {"fieldname": "percent", "label": "Відсоток / націнка", "fieldtype": "Float", "precision": 2, "default": 0, "reqd": 0, "depends_on_method": ["from_price_type", "by_percent", "from_counterparty_price"]},
    {"fieldname": "amount", "label": "Сума", "fieldtype": "Currency", "precision": 2, "default": 0, "reqd": 0, "depends_on_method": ["by_amount"]},
    {"fieldname": "fill_mode", "label": "Режим заповнення", "fieldtype": "Select", "options": enums.options("price_fill_mode"), "default": enums.default("price_fill_mode"), "reqd": 1},
    {"fieldname": "rounding_method", "label": "Спосіб округлення", "fieldtype": "Select", "options": enums.options("rounding_method"), "reqd": 1},
    {"fieldname": "round_up", "label": "Округлювати вгору", "fieldtype": "Check", "reqd": 0},
    {"fieldname": "price_date", "label": "Дата цін", "fieldtype": "Datetime", "reqd": 1},
    {"fieldname": "item_group", "label": "Група / категорія", "fieldtype": "Link", "options": "Item Group", "reqd": 0},
    {"fieldname": "item_kind", "label": "Тип номенклатури", "fieldtype": "Select", "reqd": 0},
    {"fieldname": "only_with_source", "label": "Лише номенклатура з цінами джерела", "fieldtype": "Check", "default": 1, "reqd": 0, "depends_on_method": ["from_price_type", "from_counterparty_price"]},
    {"fieldname": "price_setting_document", "label": "Сформований документ", "fieldtype": "Link", "options": "Price Setting", "reqd": 0, "read_only": 1},
]

# Preview table in the order of the docs (algorithm step 6).
RESULT_COLUMNS = [
    {"fieldname": "selected", "label": "Створити", "fieldtype": "Check", "editable": 1},
    {"fieldname": "item", "label": "Номенклатура", "fieldtype": "Link", "options": "Item", "editable": 0},
    {"fieldname": "item_variant", "label": "Характеристика", "fieldtype": "Link", "options": "Item Variant", "editable": 0},
    {"fieldname": "old_price", "label": "Стара ціна", "fieldtype": "Currency", "precision": 2, "editable": 0},
    {"fieldname": "new_price", "label": "Нова ціна", "fieldtype": "Currency", "precision": 2, "editable": 1},
    {"fieldname": "change_percent", "label": "Зміна, %", "fieldtype": "Percent", "precision": 2, "editable": 0},
]

BUTTONS = [{"action": "calculate", "label": "Розрахувати"}, {"action": "create_document", "label": "Створити документ"}]


@frappe.whitelist()
def get_layout() -> dict:
    """Return the static structure of the page; reads and writes nothing."""
    if frappe.session.user != "Administrator" and not ALLOWED_ROLES.intersection(frappe.get_roles()):
        frappe.throw("Недостатньо прав для відкриття сторінки", frappe.PermissionError)
    return {
        "parameters": [dict(p) for p in PARAMETERS],
        "columns": [dict(c) for c in RESULT_COLUMNS],
        "buttons": [dict(b) for b in BUTTONS],
    }
