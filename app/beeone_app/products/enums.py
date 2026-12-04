# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми «номенклатура» (NOM-001).

Усі перерахування підсистеми існують як одне джерело істини в enums.py:
поля Select інших задач беруть варіанти звідси, зберігаються ідентифікатори,
підписи — українські переклади.
"""

from typing import List, Optional, Tuple

# 6 переліків підсистеми «номенклатура»
ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Тип номенклатури
    "item_type": [
        ("stock", "Запас"),
        ("service", "Послуга"),
        ("work", "Робота"),
        ("operation", "Операція"),
        ("bundle", "Набір"),
    ],
    # 2. Спосіб поповнення
    "replenishment_method": [
        ("purchase", "Закупівля"),
        ("production", "Виробництво"),
        ("processing", "Переробка"),
    ],
    # 3. Спосіб списання
    "write_off_method": [
        ("average", "За середньою вартістю"),
        ("fifo", "FIFO"),
    ],
    # 4. Тип штрихкоду
    "barcode_type": [
        ("ean13", "EAN-13"),
        ("ean8", "EAN-8"),
        ("upca", "UPC-A"),
        ("itf14", "ITF-14"),
        ("internal", "Внутрішній"),
        ("weighed", "Ваговий"),
        ("other", "Інший"),
    ],
    # 5. Вид ставки ПДВ
    "vat_kind": [
        ("taxable", "Оподатковується"),
        ("exempt", "Звільнено"),
        ("not_object", "Не об'єкт"),
    ],
    # 6. Стан серійного номера
    "serial_state": [
        ("in_stock", "На складі"),
        ("shipped", "Відвантажено"),
        ("written_off", "Списано"),
        ("unknown", "Невідомо"),
    ],
}

# Значення за замовчуванням
_DEFAULTS: dict[str, str] = {
    "replenishment_method": "purchase",
    "vat_kind": "taxable",
}


def _get_enum_list(name: str) -> list[tuple[str, str]]:
    if name not in ENUMS:
        raise KeyError(f"Unknown enumeration '{name}'")
    return ENUMS[name]


def ids(name: str) -> list[str]:
    """Повертає список усіх ідентифікаторів переліку."""
    return [item[0] for item in _get_enum_list(name)]


def selectable_ids(name: str) -> list[str]:
    """Повертає список ідентифікаторів, доступних для вибору у формах.

    Для replenishment_method значення processing зарезервоване і не пропонується.
    Для решти переліків повертаються всі ідентифікатори.
    """
    all_ids = ids(name)
    if name == "replenishment_method":
        return [id_ for id_ in all_ids if id_ != "processing"]
    return all_ids


def options(name: str) -> str:
    """Повертає ідентифікатори через новий рядок для поля Select."""
    return "\n".join(ids(name))


def label(name: str, id_: str) -> str:
    """Повертає український підпис для ідентифікатора переліку."""
    enum_list = _get_enum_list(name)
    for ident, lbl in enum_list:
        if ident == id_:
            return lbl
    raise KeyError(f"Unknown id '{id_}' for enumeration '{name}'")


def default(name: str) -> Optional[str]:
    """Повертає значення за замовчуванням для переліку або None."""
    _get_enum_list(name)
    return _DEFAULTS.get(name)
