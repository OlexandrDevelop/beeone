# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми «бюджетування» (BUD-001).

Значення зберігаються англійськими ідентифікаторами (Select), переклад —
у translations/uk.csv. Джерело: docs/бюджетування/перерахування.md.
"""

# Періодичність сценарію; перше значення — за замовчуванням
SCENARIO_PERIODICITY = ["month", "quarter", "year"]

# Вид бюджету; перше значення — за замовчуванням
BUDGET_KIND = ["income_expense", "cash_flow", "balance"]

# Напрям показника бюджету
BUDGET_DIRECTION = ["income", "expense", "receipt", "payment", "balance"]

# Стан бюджету
BUDGET_STATE = ["draft", "approved"]

# Крок періоду в місяцях
STEP_MONTHS = {"month": 1, "quarter": 3, "year": 12}

_KIND_DIRECTIONS = {
    "income_expense": ("income", "expense"),
    "cash_flow": ("receipt", "payment"),
    "balance": ("balance",),
}


def kind_directions(kind: str) -> tuple:
    """Повертає напрями показників, допустимі для виду бюджету."""
    try:
        return _KIND_DIRECTIONS[kind]
    except KeyError:
        raise ValueError(f"Unknown budget kind '{kind}'") from None
