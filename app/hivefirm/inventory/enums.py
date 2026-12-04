# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми «склад» (SKL-001).

Усі перерахування підсистеми склад як константи-кортежі, опції для полів Select,
функції options() та label(), а також розрахунковий показник count_row_result().
"""

from typing import Any, Tuple, Union

# Константи-кортежі значень перерахувань
STOCK_TRANSFER_OPERATION_KIND: tuple[str, ...] = (
    "between_warehouses",
    "to_retail",
    "to_department",
)

STOCK_WRITE_OFF_OPERATION_KIND: tuple[str, ...] = (
    "shortage",
    "spoilage",
    "to_expenses",
)

STOCK_SURPLUS_OPERATION_KIND: tuple[str, ...] = (
    "surplus",
    "other",
)

STOCK_OWNER: tuple[str, ...] = (
    "own",
    "consigned",
)

CONSIGNMENT_KIND: tuple[str, ...] = (
    "transferred",
    "accepted",
)

CONSIGNMENT_STATE: tuple[str, ...] = (
    "on_hand",
    "sold",
)

COUNT_ROW_RESULT: tuple[str, ...] = (
    "surplus",
    "shortage",
    "match",
)

# Відображення переліків у словник кортежів значень
ENUMS: dict[str, tuple[str, ...]] = {
    "stock_transfer_operation_kind": STOCK_TRANSFER_OPERATION_KIND,
    "stock_write_off_operation_kind": STOCK_WRITE_OFF_OPERATION_KIND,
    "stock_surplus_operation_kind": STOCK_SURPLUS_OPERATION_KIND,
    "stock_owner": STOCK_OWNER,
    "consignment_kind": CONSIGNMENT_KIND,
    "consignment_state": CONSIGNMENT_STATE,
    "count_row_result": COUNT_ROW_RESULT,
}

# Словник підписів (значення -> український підпис) для кожного перерахування
_LABELS: dict[str, dict[str, str]] = {
    "stock_transfer_operation_kind": {
        "between_warehouses": "Між складами",
        "to_retail": "У роздрібний магазин",
        "to_department": "Передача в підрозділ",
    },
    "stock_write_off_operation_kind": {
        "shortage": "Нестача",
        "spoilage": "Псування",
        "to_expenses": "На витрати",
    },
    "stock_surplus_operation_kind": {
        "surplus": "Надлишки",
        "other": "Інше оприбуткування",
    },
    "stock_owner": {
        "own": "Власні",
        "consigned": "Прийняті на комісію",
    },
    "consignment_kind": {
        "transferred": "Передані комісіонеру",
        "accepted": "Прийняті від комітента",
    },
    "consignment_state": {
        "on_hand": "У наявності",
        "sold": "Продано, звіт не складено",
    },
    "count_row_result": {
        "surplus": "Надлишок",
        "shortage": "Нестача",
        "match": "Збігається",
    },
}

# Карта кортеж до ключа переліку
_TUPLE_TO_NAME: dict[tuple[str, ...], str] = {
    STOCK_TRANSFER_OPERATION_KIND: "stock_transfer_operation_kind",
    STOCK_WRITE_OFF_OPERATION_KIND: "stock_write_off_operation_kind",
    STOCK_SURPLUS_OPERATION_KIND: "stock_surplus_operation_kind",
    STOCK_OWNER: "stock_owner",
    CONSIGNMENT_KIND: "consignment_kind",
    CONSIGNMENT_STATE: "consignment_state",
    COUNT_ROW_RESULT: "count_row_result",
}


def _resolve_enum_name(enum_val: Any) -> str:
    """Визначає ім'я переліку з кортежу або рядка."""
    if isinstance(enum_val, tuple):
        if enum_val in _TUPLE_TO_NAME:
            return _TUPLE_TO_NAME[enum_val]
        raise ValueError(f"Unknown enum tuple: {enum_val}")
    if isinstance(enum_val, str):
        key = enum_val.strip().lower()
        if key in ENUMS:
            return key
        raise ValueError(f"Unknown enum name: {enum_val}")
    raise TypeError(f"Expected tuple or str, got {type(enum_val).__name__}")


def options(enum_val: Union[tuple[str, ...], str]) -> str:
    """Повертає рядок опцій для поля Select (значення через новий рядок)."""
    name = _resolve_enum_name(enum_val)
    return "\n".join(ENUMS[name])


def label(enum_val: Union[tuple[str, ...], str], value: str) -> str:
    """Повертає український переклад для значення перерахування."""
    name = _resolve_enum_name(enum_val)
    enum_labels = _LABELS[name]
    if value not in enum_labels:
        raise KeyError(f"Unknown value '{value}' for enum '{name}'")
    return enum_labels[value]


def count_row_result(deviation_qty: Union[int, float]) -> str:
    """Розрахунковий показник «Вид дії інвентаризації».

    > 0 — surplus («Надлишок»)
    < 0 — shortage («Нестача»)
    0 — match («Збігається»)
    """
    if deviation_qty > 0:
        return "surplus"
    elif deviation_qty < 0:
        return "shortage"
    else:
        return "match"
