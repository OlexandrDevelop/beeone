# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми «роздріб» (ROZ-001).

Усі перерахування підсистеми «роздріб» існують як Python-словники з ідентифікаторами
й українськими назвами та як рядки опцій для полів Select; інші задачі беруть значення
лише звідси.
"""

from typing import List, Tuple

# 1. Провайдер фіскалізації
FISCAL_PROVIDER: list[tuple[str, str]] = [
    ("checkbox", "Checkbox"),
    ("vchasno_kasa", "Вчасно.Каса"),
    ("dps_prro", "ПРРО ДПС"),
    ("mg_helpmicro", "Апаратний РРО MG (Хелп Мікро)"),
    ("emulator", "Емулятор"),
]

# 2. Режим мережі провайдера
FISCAL_MODE: list[tuple[str, str]] = [
    ("online", "Онлайн"),
    ("offline", "Офлайн"),
]

# 3. Статус чека
RECEIPT_STATUS: list[tuple[str, str]] = [
    ("draft", "Чернетка"),
    ("awaiting_payment", "Очікує оплати"),
    ("fiscalized", "Фіскалізовано"),
    ("offline_pending", "Очікує відправки"),
    ("fiscal_error", "Помилка фіскалізації"),
    ("cancelled", "Скасовано"),
    ("returned", "Повернено"),
]

# 4. Вид оплати
PAYMENT_KIND: list[tuple[str, str]] = [
    ("cash", "Готівка"),
    ("card", "Картка"),
    ("bonus", "Бонуси / сертифікат"),
]

# 5. Стан зміни
SHIFT_STATE: list[tuple[str, str]] = [
    ("open", "Відкрита"),
    ("closed", "Закрита"),
    ("closing", "Закривається"),
    ("close_error", "Помилка закриття"),
]

# 6. Вид службової операції
CASH_MOVEMENT_KIND: list[tuple[str, str]] = [
    ("service_in", "Внесення"),
    ("service_out", "Видача (інкасація)"),
]

# 7. Вид операції чека
RECEIPT_KIND: list[tuple[str, str]] = [
    ("sell", "Продаж"),
    ("return", "Повернення"),
]

# 8. Джерело події каси (журнал дій каси, ROZ-300)
POS_EVENT_SOURCE: list[tuple[str, str]] = [
    ("page", "РМК"),
    ("agent", "Програма каси"),
    ("server", "Сервер"),
]

# 9. Рівень події (журнал дій каси, ROZ-300)
POS_EVENT_LEVEL: list[tuple[str, str]] = [
    ("info", "Інформація"),
    ("warning", "Попередження"),
    ("error", "Помилка"),
]

# Словник усіх перерахувань
ENUMS: dict[str, list[tuple[str, str]]] = {
    "pos_event_source": POS_EVENT_SOURCE,
    "pos_event_level": POS_EVENT_LEVEL,
    "fiscal_provider": FISCAL_PROVIDER,
    "fiscal_mode": FISCAL_MODE,
    "receipt_status": RECEIPT_STATUS,
    "payment_kind": PAYMENT_KIND,
    "shift_state": SHIFT_STATE,
    "cash_movement_kind": CASH_MOVEMENT_KIND,
    "receipt_kind": RECEIPT_KIND,
}


def _get_enum(enum_name: str) -> list[tuple[str, str]]:
    norm = str(enum_name).lower().strip()
    if norm in ENUMS:
        return ENUMS[norm]
    raise ValueError(f"Unknown enum '{enum_name}'")


def ids(enum_name: str) -> list[str]:
    """Повертає список ідентифікаторів переліку. Невідоме значення — ValueError."""
    return [item[0] for item in _get_enum(enum_name)]


def options(enum_name: str) -> str:
    """Повертає рядок опцій (ідентифікатори через новий рядок для Select.options). Невідоме значення — ValueError."""
    return "\n".join(ids(enum_name))


def label(enum_name: str, value: str) -> str:
    """Повертає українську назву за ідентифікатором значення. Невідоме значення або перелік — ValueError."""
    enum_list = _get_enum(enum_name)
    for ident, lbl in enum_list:
        if ident == value:
            return lbl
    raise ValueError(f"Unknown value '{value}' for enum '{enum_name}'")
