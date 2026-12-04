# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми «роботи і послуги» (ROB-001).

Усі перерахування підсистеми «роботи і послуги» визначені в одному місці,
їхні ідентифікатори й українські мітки збігаються з документацією,
їх використовують поля Select усіх DocType підсистеми.
"""

from typing import List, Tuple

# Переліки підсистеми «роботи і послуги» згідно з docs/роботи-і-послуги/перерахування.md
ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Тип ресурсу
    "resource_type": [
        ("employee", "Співробітник"),
        ("equipment", "Обладнання"),
        ("workplace", "Робоче місце"),
        ("room", "Приміщення"),
    ],
    # 2. Вид запису відпрацьованого часу
    "worked_time_kind": [
        ("hourly", "Погодинний"),
        ("piecework", "Відрядний"),
    ],
    # 3. Стан відрядного наряду
    "piecework_state": [
        ("done", "Виконано"),
        ("paid", "Оплачено"),
    ],
    # 4. Вид завантаження ресурсу
    "load_kind": [
        ("work_order", "Замовлення-наряд"),
        ("unavailable", "Недоступність"),
    ],
    # 5. Періодичність планування
    "planning_periodicity": [
        ("day", "День"),
        ("week", "Тиждень"),
        ("month", "Місяць"),
    ],
}

# Окремі константи для сумісності
RESOURCE_TYPES = ENUMS["resource_type"]
WORKED_TIME_KINDS = ENUMS["worked_time_kind"]
PIECEWORK_STATES = ENUMS["piecework_state"]
LOAD_KINDS = ENUMS["load_kind"]
PLANNING_PERIODICITIES = ENUMS["planning_periodicity"]

# Значення за замовчуванням
_DEFAULTS: dict[str, str] = {
    "resource_type": "equipment",
    "worked_time_kind": "hourly",
    "piecework_state": "done",
    "load_kind": "work_order",
    "planning_periodicity": "week",
}

# Аліаси назв перерахувань
_ENUM_ALIASES: dict[str, str] = {
    "resource_types": "resource_type",
    "resource_kind_type": "resource_type",
    "resource_kind_types": "resource_type",
    "worked_time_kinds": "worked_time_kind",
    "work_time_kind": "worked_time_kind",
    "work_time_kinds": "worked_time_kind",
    "time_record_kind": "worked_time_kind",
    "time_record_kinds": "worked_time_kind",
    "piecework_states": "piecework_state",
    "piecework_order_state": "piecework_state",
    "piecework_order_states": "piecework_state",
    "work_order_state": "piecework_state",
    "work_order_states": "piecework_state",
    "job_order_state": "piecework_state",
    "job_order_states": "piecework_state",
    "order_state": "piecework_state",
    "load_kinds": "load_kind",
    "resource_load_kind": "load_kind",
    "resource_load_kinds": "load_kind",
    "planning_periodicities": "planning_periodicity",
    "planner_periodicity": "planning_periodicity",
    "planner_periodicities": "planning_periodicity",
    "planner_view_mode": "planning_periodicity",
    "view_mode": "planning_periodicity",
    "view_modes": "planning_periodicity",
    "periodicity": "planning_periodicity",
    "periodicities": "planning_periodicity",
}

# Аліаси значень
_VALUE_ALIASES: dict[str, str] = {
    "worker": "employee",
    "staff": "employee",
    "machinery": "equipment",
    "work_station": "workplace",
    "completed": "done",
    "settled": "paid",
    "daily": "day",
    "weekly": "week",
    "monthly": "month",
}


def _resolve_name(name: str) -> str:
    key = name.lower()
    if key in ENUMS:
        return key
    if key in _ENUM_ALIASES:
        return _ENUM_ALIASES[key]
    raise KeyError(f"Unknown enumeration '{name}'")


def ids(name: str) -> list[str]:
    """Повертає список ідентифікаторів переліку."""
    enum_key = _resolve_name(name)
    return [item[0] for item in ENUMS[enum_key]]


def options(name: str) -> str:
    """Повертає ідентифікатори через новий рядок для поля Select."""
    return "\n".join(ids(name))


def label(name: str, value: str) -> str:
    """Повертає українську мітку для ідентифікатора переліку."""
    enum_key = _resolve_name(name)
    val = _VALUE_ALIASES.get(value, value)
    for ident, lbl in ENUMS[enum_key]:
        if ident == val or ident == value:
            return lbl
    raise KeyError(f"Unknown value '{value}' for enumeration '{name}'")


def default(name: str) -> str:
    """Повертає значення за замовчуванням для переліку."""
    enum_key = _resolve_name(name)
    if enum_key in _DEFAULTS:
        return _DEFAULTS[enum_key]
    return ENUMS[enum_key][0][0]
