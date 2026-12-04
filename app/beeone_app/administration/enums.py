# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми «адміністрування» (ADM-001).

Усі перерахування підсистеми існують як одне джерело істини:
поля Select інших задач беруть варіанти звідси, значення зберігаються
ідентифікаторами, підписи — українські переклади.
"""

from typing import Any, List, Optional, Tuple, Union

ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Види доступу
    "access_kind": [
        ("organization", "Організації"),
        ("warehouse", "Склади"),
        ("counterparty_group", "Групи контрагентів"),
    ],
    # 2. Обсяг перепроведення
    "scope": [
        ("posted", "Проведені"),
        ("all", "Проведені і непроведені"),
    ],
    # 3. Дія при помилці
    "on_error": [
        ("stop", "Зупинитися"),
        ("continue", "Пропустити і продовжити"),
    ],
    # 4. Режим видалення
    "mode": [
        ("all", "Автоматично всі позначені"),
        ("selected", "Вибірково"),
    ],
    # 5. Об'єкт завантаження
    "target": [
        ("item", "Номенклатура"),
        ("counterparty", "Контрагенти"),
        ("item_price", "Ціни номенклатури"),
    ],
    # 6. Режим завантаження
    "import_mode": [
        ("insert", "Лише створити нові"),
        ("update", "Лише оновити наявні"),
        ("upsert", "Створити або оновити"),
    ],
    # 7. Політика помилок
    "error_policy": [
        ("skip", "Пропускати помилкові"),
        ("abort", "Все або нічого"),
    ],
    # 8. Критерій пошуку дублів
    "criteria": [
        ("edrpou", "За ЄДРПОУ/РНОКПП"),
        ("itn", "За ІПН"),
        ("name", "За найменуванням"),
        ("all", "За кодами і найменуванням"),
    ],
    # 9. Напрям обміну
    "direction": [
        ("Import", "Імпорт"),
        ("Export", "Експорт"),
    ],
    # 10. Розклад
    "schedule": [
        ("Manual", "Вручну"),
        ("Hourly", "Щогодини"),
        ("Daily", "Щодня"),
        ("Weekly", "Щотижня"),
    ],
    # 11. Статус запуску
    "last_status": [
        ("Success", "Успішно"),
        ("Partial", "Частково"),
        ("Failed", "Помилка"),
    ],
    # 12. Перетворення значення
    "transform": [
        ("Strip", "Обрізати пробіли"),
        ("Upper", "Верхній регістр"),
        ("Lower", "Нижній регістр"),
        ("Number", "Число"),
        ("Integer", "Ціле"),
        ("Date", "Дата"),
    ],
    # 13. Дія журналу змін
    "action": [
        ("Create", "Створення"),
        ("Update", "Зміна"),
        ("Submit", "Проведення"),
        ("Cancel", "Скасування проведення"),
        ("Delete", "Видалення"),
    ],
    # 14. Рівні журналювання
    "log_level": [
        ("info", "Інформація"),
        ("warning", "Попередження"),
        ("error", "Помилка"),
    ],
}

# Значення за замовчуванням
_DEFAULTS: dict[str, str] = {
    "scope": "posted",
    "on_error": "continue",
    "mode": "all",
    "target": "item",
    "import_mode": "upsert",
    "error_policy": "skip",
    "criteria": "edrpou",
    "schedule": "Manual",
}


def _get_enum_list(name: str) -> list[tuple[str, str]]:
    if name not in ENUMS:
        raise KeyError(f"Unknown enumeration '{name}'")
    return ENUMS[name]


def ids(name: str) -> list[str]:
    """Повертає список ідентифікаторів переліку."""
    return [item[0] for item in _get_enum_list(name)]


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
    """Повертає значення за замовчуванням для переліку."""
    _get_enum_list(name)
    if name in _DEFAULTS:
        return _DEFAULTS[name]
    raise KeyError(f"No default value for enumeration '{name}'")
