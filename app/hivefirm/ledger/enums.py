# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми бухоблік (BUH-006).

Визначає 10 констант-переліків, їх опції для полів Select, функції label() та options(),
а також значення за замовчуванням.
"""

from typing import Any, Optional, Union

# 1. Вид рахунку (account_kind)
ACCOUNT_KIND = (
    ("active", "Активний"),
    ("passive", "Пасивний"),
    ("active_passive", "Активно-пасивний"),
)

# 2. Вид руху бухгалтерії (entry_side)
ENTRY_SIDE = (
    ("debit", "Дебет"),
    ("credit", "Кредит"),
)

# 3. Форма фінансової звітності (statement_form)
STATEMENT_FORM = (
    ("full", "Повна (НП(С)БО 1)"),
    ("small", "Мала (НП(С)БО 25, форми 1-м, 2-м)"),
    ("micro", "Мікро (НП(С)БО 25, форми 1-мс, 2-мс)"),
)

# 4. Періодичність закриття фінансового результату (result_closing_period)
RESULT_CLOSING_PERIOD = (
    ("month", "Щомісяця"),
    ("quarter", "Щокварталу"),
    ("year", "Щороку"),
)
RESULT_CLOSING_PERIOD_DEFAULT = "month"

# 5. Крок закриття періоду (closing_step)
CLOSING_STEP = (
    ("check", "Перевірка"),
    ("cost_adjustment", "Коригування собівартості"),
    ("fx_revaluation", "Курсові різниці"),
    ("production_costs", "Розподіл виробничих витрат"),
    ("close_income_expense", "Закриття доходів і витрат"),
    ("close_result", "Закриття рахунку 79"),
)

# 6. Стан кроку закриття (closing_step_state)
CLOSING_STEP_STATE = (
    ("pending", "Не виконано"),
    ("done", "Виконано"),
    ("warning", "Виконано з попередженнями"),
    ("error", "Помилка"),
    ("skipped", "Не потрібен"),
)

# 7. Елемент операційних витрат (expense_element)
EXPENSE_ELEMENT = (
    ("materials", "Матеріальні затрати"),
    ("labour", "Витрати на оплату праці"),
    ("social", "Відрахування на соціальні заходи"),
    ("depreciation", "Амортизація"),
    ("other", "Інші операційні витрати"),
)
EXPENSE_ELEMENT_DEFAULT = "other"

# 8. Призначення рахунку обліку (account_purpose)
ACCOUNT_PURPOSE = (
    ("stock", "Запаси"),
    ("revenue", "Дохід від реалізації"),
    ("cost_of_sales", "Собівартість реалізації"),
    ("consigned_stock", "Запаси, передані на комісію"),
    ("settlements", "Розрахунки з контрагентом"),
    ("advances", "Аванси за розрахунками"),
    ("income_expense", "Доходи і витрати за статтею"),
    ("payroll_expense", "Витрати на оплату праці"),
)

# 9. Вид резерву (provision_kind), BUH-215
PROVISION_KIND = (
    ("doubtful_debts", "Резерв сумнівних боргів"),
    ("vacation", "Резерв відпусток"),
    ("warranty", "Забезпечення гарантійних зобов'язань"),
)
ProvisionKind = PROVISION_KIND

# 10. Метод резерву сумнівних боргів (doubtful_debt_method), BUH-215
DOUBTFUL_DEBT_METHOD = (
    ("classification", "Класифікація за строками непогашення"),
    ("coefficient", "Коефіцієнт сумнівності"),
    ("absolute", "Абсолютна сума сумнівної заборгованості"),
)
DOUBTFUL_DEBT_METHOD_DEFAULT = "classification"
DoubtfulDebtMethod = DOUBTFUL_DEBT_METHOD


def options(enum_obj: Any) -> str:
    """Повертає рядок опцій для поля Select (значення через новий рядок)."""
    if isinstance(enum_obj, (tuple, list)):
        return "\n".join(str(item[0]) if isinstance(item, (tuple, list)) else str(item) for item in enum_obj)
    if isinstance(enum_obj, dict):
        return "\n".join(str(k) for k in enum_obj.keys())
    return str(enum_obj)


# Константи для полів Select
ACCOUNT_KIND_OPTIONS = options(ACCOUNT_KIND)
ENTRY_SIDE_OPTIONS = options(ENTRY_SIDE)
STATEMENT_FORM_OPTIONS = options(STATEMENT_FORM)
RESULT_CLOSING_PERIOD_OPTIONS = options(RESULT_CLOSING_PERIOD)
CLOSING_STEP_OPTIONS = options(CLOSING_STEP)
CLOSING_STEP_STATE_OPTIONS = options(CLOSING_STEP_STATE)
EXPENSE_ELEMENT_OPTIONS = options(EXPENSE_ELEMENT)
ACCOUNT_PURPOSE_OPTIONS = options(ACCOUNT_PURPOSE)
PROVISION_KIND_OPTIONS = options(PROVISION_KIND)
DOUBTFUL_DEBT_METHOD_OPTIONS = options(DOUBTFUL_DEBT_METHOD)


def label(enum_obj: Any, value: str) -> str:
    """Повертає українську назву за ідентифікатором значення переліку."""
    if isinstance(enum_obj, (tuple, list)):
        for item in enum_obj:
            if isinstance(item, (tuple, list)) and len(item) >= 2:
                if str(item[0]) == str(value):
                    return str(item[1])
    elif isinstance(enum_obj, dict):
        if value in enum_obj:
            return str(enum_obj[value])
    return str(value)


_DEFAULTS = {
    "RESULT_CLOSING_PERIOD": RESULT_CLOSING_PERIOD_DEFAULT,
    "result_closing_period": RESULT_CLOSING_PERIOD_DEFAULT,
    RESULT_CLOSING_PERIOD: RESULT_CLOSING_PERIOD_DEFAULT,
    "EXPENSE_ELEMENT": EXPENSE_ELEMENT_DEFAULT,
    "expense_element": EXPENSE_ELEMENT_DEFAULT,
    EXPENSE_ELEMENT: EXPENSE_ELEMENT_DEFAULT,
    "DOUBTFUL_DEBT_METHOD": DOUBTFUL_DEBT_METHOD_DEFAULT,
    "doubtful_debt_method": DOUBTFUL_DEBT_METHOD_DEFAULT,
    DOUBTFUL_DEBT_METHOD: DOUBTFUL_DEBT_METHOD_DEFAULT,
}


def default(enum_obj: Any) -> Optional[str]:
    """Повертає значення за замовчуванням для переліку, якщо воно визначене."""
    if enum_obj in _DEFAULTS:
        return _DEFAULTS[enum_obj]
    if isinstance(enum_obj, str):
        return _DEFAULTS.get(enum_obj.upper(), _DEFAULTS.get(enum_obj.lower()))
    return None
