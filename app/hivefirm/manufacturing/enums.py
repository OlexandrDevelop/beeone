# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми «виробництво» (VYR-001).

Усі перерахування підсистеми «виробництво» визначені в одному місці згідно з docs/виробництво/перерахування.md:
- Вид операції виробництва (production_operation_kind)
- Стан замовлення на виробництво (production_order_state)
- Стан специфікації (bom_state)
- Вид кількості матеріалу у специфікації (bom_qty_kind)
- Елемент витрат виробництва (production_cost_element)
- Спосіб врахування оплати праці (production_labour_source)
"""

from typing import List, Tuple

# Переліки підсистеми виробництва згідно з docs/виробництво/перерахування.md
ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Вид операції виробництва
    "production_operation_kind": [
        ("assembly", "Складання"),
        ("disassembly", "Розбирання"),
    ],
    # 2. Стан замовлення на виробництво
    "production_order_state": [
        ("planned", "Планується"),
        ("in_progress", "У виробництві"),
        ("completed", "Виконано"),
        ("closed", "Закрито"),
        ("canceled", "Скасовано"),
    ],
    # 3. Стан специфікації
    "bom_state": [
        ("draft", "Чернетка"),
        ("active", "Діюча"),
        ("closed", "Закрита"),
    ],
    # 4. Вид кількості матеріалу у специфікації
    "bom_qty_kind": [
        ("per_unit", "На одиницю продукції"),
        ("fixed", "На весь випуск"),
    ],
    # 5. Елемент витрат виробництва
    "production_cost_element": [
        ("materials", "Матеріали"),
        ("labour", "Оплата праці"),
        ("ssc", "Внески ЄСВ"),
        ("other", "Інші витрати"),
    ],
    # 6. Спосіб врахування оплати праці
    "production_labour_source": [
        ("norms", "За нормативом операцій"),
        ("wip", "З незавершеного виробництва"),
    ],
}

# Значення за замовчуванням
_DEFAULTS: dict[str, str] = {
    "production_operation_kind": "assembly",
    "production_order_state": "planned",
    "bom_state": "active",
    "bom_qty_kind": "per_unit",
    "production_cost_element": "materials",
    "production_labour_source": "norms",
}

# Аліаси назв перерахувань
_NAME_ALIASES: dict[str, str] = {
    "production_operation_kinds": "production_operation_kind",
    "operation_kind": "production_operation_kind",
    "operation_kinds": "production_operation_kind",
    "bom_type": "production_operation_kind",
    "bom_types": "production_operation_kind",
    "specification_type": "production_operation_kind",
    "specification_types": "production_operation_kind",
    "manufacturing_operation_kind": "production_operation_kind",
    "production_order_states": "production_order_state",
    "production_state": "production_order_state",
    "production_states": "production_order_state",
    "order_state": "production_order_state",
    "order_states": "production_order_state",
    "manufacturing_state": "production_order_state",
    "manufacturing_order_state": "production_order_state",
    "bom_states": "bom_state",
    "specification_state": "bom_state",
    "specification_states": "bom_state",
    "bom_status": "bom_state",
    "bom_qty_kinds": "bom_qty_kind",
    "qty_kind": "bom_qty_kind",
    "qty_kinds": "bom_qty_kind",
    "material_qty_kind": "bom_qty_kind",
    "material_qty_kinds": "bom_qty_kind",
    "bom_quantity_kind": "bom_qty_kind",
    "production_cost_elements": "production_cost_element",
    "cost_element": "production_cost_element",
    "cost_elements": "production_cost_element",
    "manufacturing_cost_element": "production_cost_element",
    "production_labour_sources": "production_labour_source",
    "production_labor_source": "production_labour_source",
    "production_labor_sources": "production_labour_source",
    "labour_source": "production_labour_source",
    "labour_sources": "production_labour_source",
    "labor_source": "production_labour_source",
    "labor_sources": "production_labour_source",
    "cost_distribution_method": "production_labour_source",
    "cost_distribution_methods": "production_labour_source",
    "distribution_method": "production_labour_source",
    "distribution_methods": "production_labour_source",
    "labour_cost_method": "production_labour_source",
}

# Аліаси значень
_VALUE_ALIASES: dict[str, str] = {
    "open": "planned",
    "cancelled": "canceled",
    "done": "completed",
    "labor": "labour",
    "esv": "ssc",
    "norm": "norms",
    "by_norms": "norms",
    "actual": "wip",
    "unit": "per_unit",
    "total": "fixed",
}

# Прямий доступ як константи
PRODUCTION_OPERATION_KINDS = ENUMS["production_operation_kind"]
PRODUCTION_ORDER_STATES = ENUMS["production_order_state"]
BOM_STATES = ENUMS["bom_state"]
BOM_QTY_KINDS = ENUMS["bom_qty_kind"]
PRODUCTION_COST_ELEMENTS = ENUMS["production_cost_element"]
PRODUCTION_LABOUR_SOURCES = ENUMS["production_labour_source"]


def _resolve_name(name: str) -> str:
    key = name.lower()
    if key in ENUMS:
        return key
    if key in _NAME_ALIASES:
        return _NAME_ALIASES[key]
    raise KeyError(f"Unknown enumeration '{name}'")


def _get_enum_list(name: str) -> list[tuple[str, str]]:
    resolved = _resolve_name(name)
    return ENUMS[resolved]


def ids(name: str) -> list[str]:
    """Повертає список ідентифікаторів переліку."""
    return [item[0] for item in _get_enum_list(name)]


def options(name: str) -> str:
    """Повертає ідентифікатори через новий рядок для поля Select."""
    return "\n".join(ids(name))


def label(name: str, value: str) -> str:
    """Повертає українську мітку для ідентифікатора переліку."""
    enum_list = _get_enum_list(name)
    val = _VALUE_ALIASES.get(value, value)
    for ident, lbl in enum_list:
        if ident == val or ident == value:
            return lbl
    raise KeyError(f"Unknown value '{value}' for enumeration '{name}'")


def default(name: str) -> str:
    """Повертає значення за замовчуванням для переліку."""
    resolved = _resolve_name(name)
    if resolved in _DEFAULTS:
        return _DEFAULTS[resolved]
    return ENUMS[resolved][0][0]
