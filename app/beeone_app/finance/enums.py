# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми «фінанси» (FIN-010).

Усі перерахування підсистеми існують як константи й списки Select
з українськими підписами; інші задачі беруть значення лише з beeone_app.finance.enums.
"""

from typing import Any, Optional, Sequence, Union

# 1. Тип статті доходів і витрат
ITEM_KIND: tuple[tuple[str, str], ...] = (
    ("income", "Доходи"),
    ("expense", "Витрати"),
)

# 2. Вид статті витрат
EXPENSE_CLASS: tuple[tuple[str, str], ...] = (
    ("direct", "Прямі"),
    ("indirect", "Непрямі"),
    ("cost_of_goods", "Собівартість"),
    ("exchange_difference", "Курсові різниці"),
    ("other", "Інші"),
)

# Службові класи витрат: пише тільки закриття місяця
SERVICE_EXPENSE_CLASSES: set[str] = {"cost_of_goods", "exchange_difference"}

# 3. Спосіб розподілу непрямих витрат
DISTRIBUTION_METHOD: tuple[tuple[str, str], ...] = (
    ("none", "Не розподіляти"),
    ("by_revenue", "За виручкою"),
    ("by_gross_profit", "За валовим прибутком"),
    ("by_direct_costs", "За прямими витратами"),
    ("by_cost_of_goods", "За собівартістю реалізації"),
)

# 4. Група результату
RESULT_GROUP: tuple[tuple[str, str], ...] = (
    ("income", "Доходи"),
    ("cost_of_goods", "Собівартість реалізації"),
    ("direct_expense", "Прямі витрати"),
    ("allocated_expense", "Розподілені непрямі витрати"),
    ("exchange_difference", "Курсові різниці"),
    ("other", "Інші доходи і витрати"),
)

# 5. Тип рахунку управлінського плану
ACCOUNT_TYPE: tuple[tuple[str, str], ...] = (
    ("active", "Активний"),
    ("passive", "Пасивний"),
    ("active_passive", "Активно-пасивний"),
    ("result", "Результатний"),
)

# 6. Крок закриття місяця
CLOSING_STEP: tuple[tuple[str, str], ...] = (
    ("check", "Перевірка перед закриттям"),
    ("cost", "Собівартість"),
    ("exchange_differences", "Курсові різниці"),
    ("depreciation", "Амортизація майна"),
    ("distribution", "Розподіл витрат"),
    ("financial_result", "Фінансовий результат"),
    ("lock", "Блокування періоду"),
)

STEP_ORDER: tuple[str, ...] = tuple(item[0] for item in CLOSING_STEP)

# 7. Стан закриття місяця
CLOSING_STATE: tuple[tuple[str, str], ...] = (
    ("not_started", "Не виконувалось"),
    ("in_progress", "Виконується"),
    ("closed", "Закрито"),
    ("outdated", "Потребує повторного виконання"),
)

# 8. Стан кроку закриття
STEP_STATE: tuple[tuple[str, str], ...] = (
    ("pending", "Не виконано"),
    ("done", "Виконано"),
    ("failed", "Помилка"),
    ("skipped", "Вимкнено"),
)

# Словник усіх перерахувань
ENUMS: dict[str, tuple[tuple[str, str], ...]] = {
    "item_kind": ITEM_KIND,
    "ITEM_KIND": ITEM_KIND,
    "expense_class": EXPENSE_CLASS,
    "EXPENSE_CLASS": EXPENSE_CLASS,
    "distribution_method": DISTRIBUTION_METHOD,
    "DISTRIBUTION_METHOD": DISTRIBUTION_METHOD,
    "result_group": RESULT_GROUP,
    "RESULT_GROUP": RESULT_GROUP,
    "account_type": ACCOUNT_TYPE,
    "ACCOUNT_TYPE": ACCOUNT_TYPE,
    "closing_step": CLOSING_STEP,
    "CLOSING_STEP": CLOSING_STEP,
    "closing_state": CLOSING_STATE,
    "CLOSING_STATE": CLOSING_STATE,
    "step_state": STEP_STATE,
    "STEP_STATE": STEP_STATE,
}

# Регістронезалежні псевдоніми в нижньому регістрі
item_kind = ITEM_KIND
expense_class = EXPENSE_CLASS
distribution_method = DISTRIBUTION_METHOD
result_group = RESULT_GROUP
account_type = ACCOUNT_TYPE
closing_step = CLOSING_STEP
closing_state = CLOSING_STATE
step_state = STEP_STATE


def _resolve_enum(enum: Any) -> Sequence[Any]:
    if isinstance(enum, str):
        if enum in ENUMS:
            return ENUMS[enum]
        if enum.lower() in ENUMS:
            return ENUMS[enum.lower()]
        if enum.upper() in ENUMS:
            return ENUMS[enum.upper()]
        raise KeyError(f"Unknown enumeration '{enum}'")
    if isinstance(enum, (tuple, list)):
        return enum
    if isinstance(enum, dict):
        return list(enum.items())
    raise TypeError(f"Unsupported enum structure type: {type(enum)}")


def options(enum: Any) -> str:
    """Повертає ідентифікатори через новий рядок для поля Select."""
    seq = _resolve_enum(enum)
    ids = []
    for item in seq:
        if isinstance(item, (tuple, list)) and len(item) >= 1:
            ids.append(str(item[0]))
        else:
            ids.append(str(item))
    return "\n".join(ids)


def label(enum: Any, ident: str) -> str:
    """Повертає підпис для ідентифікатора переліку."""
    seq = _resolve_enum(enum)
    for item in seq:
        if isinstance(item, (tuple, list)) and len(item) >= 2:
            if item[0] == ident:
                return item[1]
        elif isinstance(item, (tuple, list)) and len(item) == 1:
            if item[0] == ident:
                return item[0]
        elif item == ident:
            return str(item)
    raise KeyError(f"Identifier '{ident}' not found in enum")


def result_group_of(
    item_kind: str,
    expense_class: Optional[str] = None,
    predefined_id: Optional[str] = None,
    allocated: bool = False,
) -> str:
    """Визначає групу результату за типом і видом статті доходів і витрат.

    - доходи -> income, окрім статті exchange_gain (за predefined_id) -> exchange_difference
    - cost_of_goods -> cost_of_goods
    - exchange_difference -> exchange_difference
    - direct -> direct_expense
    - indirect -> allocated_expense лише при allocated=True, інакше direct_expense
    - other -> other
    """
    if item_kind == "income":
        if predefined_id == "exchange_gain":
            return "exchange_difference"
        return "income"

    if item_kind == "expense":
        if expense_class == "cost_of_goods":
            return "cost_of_goods"
        if expense_class == "exchange_difference":
            return "exchange_difference"
        if expense_class == "direct":
            return "direct_expense"
        if expense_class == "indirect":
            return "allocated_expense" if allocated else "direct_expense"
        if expense_class == "other":
            return "other"
        # якщо expense_class не вказано або інше
        return "direct_expense"

    return "other"
