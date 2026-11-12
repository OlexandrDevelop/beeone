# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми «CRM» (CRM-001).

Усі перерахування підсистеми існують як одне джерело істини:
поля Select інших задач беруть варіанти звідси, значення зберігаються
ідентифікаторами, підписи — українські переклади.
"""

from typing import Optional

ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Стан ліда
    "lead_status": [
        ("new", "Новий"),
        ("in_progress", "В роботі"),
        ("qualified", "Кваліфікований"),
        ("converted", "Перетворений"),
        ("lost", "Втрачений"),
    ],
    # 2. Вид етапу воронки
    "stage_kind": [
        ("open", "Відкритий"),
        ("won", "Виграно"),
        ("lost", "Втрачено"),
    ],
    # 3. Вид події
    "event_kind": [
        ("call", "Дзвінок"),
        ("meeting", "Зустріч"),
        ("email", "Лист"),
        ("sms", "SMS"),
        ("other", "Інше"),
    ],
    # 4. Напрям події
    "event_direction": [
        ("incoming", "Вхідна"),
        ("outgoing", "Вихідна"),
    ],
    # 5. Стан події
    "event_state": [
        ("planned", "Заплановано"),
        ("done", "Виконано"),
        ("missed", "Не відбулась"),
        ("cancelled", "Скасовано"),
    ],
    # 6. Стан завдання
    "task_state": [
        ("new", "Нове"),
        ("in_progress", "В роботі"),
        ("done", "Виконано"),
        ("cancelled", "Скасовано"),
    ],
    # 7. Пріоритет завдання
    "task_priority": [
        ("low", "Низький"),
        ("normal", "Звичайний"),
        ("high", "Високий"),
    ],
    # 8. Канал розсилки
    "mailing_channel": [
        ("email", "E-mail"),
        ("sms", "SMS"),
        ("viber", "Viber"),
    ],
    # 9. Стан розсилки
    "mailing_state": [
        ("draft", "Чернетка"),
        ("scheduled", "Заплановано"),
        ("sending", "Надсилається"),
        ("sent", "Надіслано"),
        ("partial", "Частково"),
        ("cancelled", "Скасовано"),
    ],
    # 10. Стан адресата розсилки
    "recipient_state": [
        ("queued", "У черзі"),
        ("sent", "Надіслано"),
        ("delivered", "Доставлено"),
        ("failed", "Помилка"),
        ("skipped", "Пропущено"),
    ],
}

# Значення за замовчуванням
_DEFAULTS: dict[str, str] = {
    "lead_status": "new",
    "stage_kind": "open",
    "event_kind": "call",
    "event_direction": "outgoing",
    "event_state": "planned",
    "task_state": "new",
    "task_priority": "normal",
    "mailing_channel": "email",
    "mailing_state": "draft",
    "recipient_state": "queued",
}

# Експорт констант для прямого імпорту
lead_status = ENUMS["lead_status"]
stage_kind = ENUMS["stage_kind"]
event_kind = ENUMS["event_kind"]
event_direction = ENUMS["event_direction"]
event_state = ENUMS["event_state"]
task_state = ENUMS["task_state"]
task_priority = ENUMS["task_priority"]
mailing_channel = ENUMS["mailing_channel"]
mailing_state = ENUMS["mailing_state"]
recipient_state = ENUMS["recipient_state"]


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
