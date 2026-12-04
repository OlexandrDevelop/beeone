# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми «закупівлі» (ZAK-001).

Усі перерахування підсистеми «закупівлі» визначені згідно з docs/закупівлі/перерахування.md
та специфікацією tasks/закупівлі/ZAK-001-перерахування-закупівлі-структура.md:
- Види операцій прибуткової накладної (purchase_receipt_operation_kind)
- Види операцій повернення постачальнику (supplier_return_operation_kind)
- Спосіб розподілу додаткових витрат (landed_cost_distribution)
- Вид витрат (landed_cost_kind)
- Група стану замовлення постачальнику (order_state_group)
"""

from typing import List, Tuple

# Переліки підсистеми закупівель згідно з docs/закупівлі/перерахування.md
ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Види операцій прибуткової накладної
    "purchase_receipt_operation_kind": [
        ("from_supplier", "Від постачальника"),
        ("commission_receipt", "Прийом на комісію"),
        ("toll_raw_materials", "Прийом у переробку"),
    ],
    # 2. Види операцій повернення постачальнику
    "supplier_return_operation_kind": [
        ("to_supplier", "Повернення постачальнику"),
        ("to_consignor", "Повернення комітенту"),
    ],
    # 3. Спосіб розподілу додаткових витрат
    "landed_cost_distribution": [
        ("by_amount", "Пропорційно сумі"),
        ("by_qty", "Пропорційно кількості"),
        ("by_weight", "Пропорційно вазі"),
        ("manual", "Вручну"),
    ],
    # 4. Вид витрат
    "landed_cost_kind": [
        ("delivery", "Доставка"),
        ("customs", "Митні платежі"),
        ("insurance", "Страхування"),
        ("other", "Інші витрати"),
    ],
    # 5. Група стану замовлення постачальнику
    "order_state_group": [
        ("open", "Відкрите"),
        ("in_progress", "В роботі"),
        ("completed", "Завершене"),
        ("canceled", "Скасоване"),
    ],
}

# Значення за замовчуванням
_DEFAULTS: dict[str, str] = {
    "purchase_receipt_operation_kind": "from_supplier",
    "supplier_return_operation_kind": "to_supplier",
    "landed_cost_distribution": "by_amount",
    "landed_cost_kind": "delivery",
    "order_state_group": "open",
}

# Аліаси назв перерахувань
_NAME_ALIASES: dict[str, str] = {
    "purchase_receipt_operation_kinds": "purchase_receipt_operation_kind",
    "purchase_receipt_kind": "purchase_receipt_operation_kind",
    "purchase_receipt_kinds": "purchase_receipt_operation_kind",
    "receipt_operation_kind": "purchase_receipt_operation_kind",
    "receipt_operation_kinds": "purchase_receipt_operation_kind",
    "receipt_kind": "purchase_receipt_operation_kind",
    "receipt_kinds": "purchase_receipt_operation_kind",
    "purchase_receipt_operation": "purchase_receipt_operation_kind",
    "purchase_operation_kind": "purchase_receipt_operation_kind",
    "purchase_operation_kinds": "purchase_receipt_operation_kind",
    "supplier_return_operation_kinds": "supplier_return_operation_kind",
    "return_operation_kind": "supplier_return_operation_kind",
    "return_operation_kinds": "supplier_return_operation_kind",
    "supplier_return_kind": "supplier_return_operation_kind",
    "supplier_return_kinds": "supplier_return_operation_kind",
    "return_kind": "supplier_return_operation_kind",
    "return_kinds": "supplier_return_operation_kind",
    "return_operation": "supplier_return_operation_kind",
    "landed_cost_distributions": "landed_cost_distribution",
    "distribution_method": "landed_cost_distribution",
    "distribution_methods": "landed_cost_distribution",
    "cost_distribution_method": "landed_cost_distribution",
    "cost_distribution_methods": "landed_cost_distribution",
    "landed_cost_distribution_method": "landed_cost_distribution",
    "landed_cost_distribution_methods": "landed_cost_distribution",
    "landed_cost_kinds": "landed_cost_kind",
    "cost_kind": "landed_cost_kind",
    "cost_kinds": "landed_cost_kind",
    "landed_cost_type": "landed_cost_kind",
    "landed_cost_types": "landed_cost_kind",
    "expense_kind": "landed_cost_kind",
    "expense_kinds": "landed_cost_kind",
    "order_state_groups": "order_state_group",
    "order_state": "order_state_group",
    "order_states": "order_state_group",
    "supplier_order_state_group": "order_state_group",
    "supplier_order_state_groups": "order_state_group",
    "supplier_order_state": "order_state_group",
    "supplier_order_states": "order_state_group",
    "state_group": "order_state_group",
    "state_groups": "order_state_group",
}

# Аліаси значень
_VALUE_ALIASES: dict[str, str] = {
    # purchase_receipt_operation_kind
    "commission": "commission_receipt",
    "toll_manufacturing": "toll_raw_materials",
    "processing_receipt": "toll_raw_materials",
    "processing": "toll_raw_materials",
    # supplier_return_operation_kind
    "supplier_return": "to_supplier",
    "consignor_return": "to_consignor",
    # landed_cost_distribution
    "by_quantity": "by_qty",
    "amount": "by_amount",
    "qty": "by_qty",
    "weight": "by_weight",
    # order_state_group
    "cancelled": "canceled",
    "done": "completed",
}

# Прямий доступ як константи
PURCHASE_RECEIPT_OPERATION_KINDS = ENUMS["purchase_receipt_operation_kind"]
SUPPLIER_RETURN_OPERATION_KINDS = ENUMS["supplier_return_operation_kind"]
LANDED_COST_DISTRIBUTIONS = ENUMS["landed_cost_distribution"]
LANDED_COST_KINDS = ENUMS["landed_cost_kind"]
ORDER_STATE_GROUPS = ENUMS["order_state_group"]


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
