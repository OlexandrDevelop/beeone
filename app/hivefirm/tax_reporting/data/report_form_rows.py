# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Rows and sources of the statistical forms (ZVT-033, A1).

Single source of truth: docs/звітність/статистична-звітність.md › «Колонки», «А1. Рядки і джерела (початкові)».

The rows are the supplied data of the «Рядки форми» mapping: `code` is the internal row code, the correspondence to the
rows and XSD elements of the current form is kept by the administrator. `unit` is how the computed value is expressed:
`thousand` — thousands of hryvnias (whole, half up, as row 2000 of the F2 form), `thousand_1` — thousands with one
decimal, `persons` — a whole number, `hours` — man-hours.
"""

SECTION = "A1"

# form name for the messages -> kind code
FORM_NAMES: dict[str, str] = {
    "stat_enterprise_short": "1-підприємництво (коротка)",
    "stat_labour": "1-ПВ (квартальна)",
}

# kind code -> required periodicity of the form
FORM_PERIODICITY: dict[str, str] = {
    "stat_enterprise_short": "year",
    "stat_labour": "quarter",
}

# kind code -> [(code, title, source, unit)] in the order of the codes
FORM_ROWS: dict[str, list[tuple[str, str, str, str]]] = {
    "stat_enterprise_short": [
        (
            "revenue",
            "Чистий дохід від реалізації продукції (без ПДВ, акцизу)",
            "Кт 701, 702, 703 мінус Дт 704 за рік (= рядок 2000 Ф2)",
            "thousand",
        ),
        (
            "cost_of_sales",
            "Собівартість реалізованої продукції",
            "Дт 901, 902, 903 за рік (= рядок 2050 Ф2)",
            "thousand",
        ),
        (
            "employees_avg",
            "Середня кількість працівників",
            "Середньооблікова кількість за рік з кадрових даних (наказ Держстату № 286)",
            "persons",
        ),
        (
            "payroll_fund",
            "Витрати на оплату праці",
            "Дт 661 з рахунками витрат за рік (ЗП-1)",
            "thousand",
        ),
    ],
    "stat_labour": [
        (
            "employees_avg",
            "Середньооблікова кількість штатних працівників",
            "Кадрові дані за квартал (наказ Держстату № 286)",
            "persons",
        ),
        (
            "payroll_fund",
            "Фонд оплати праці штатних працівників",
            "Нарахування видів, що входять у фонд оплати праці, за квартал (наказ Держстату № 5)",
            "thousand_1",
        ),
        (
            "hours_worked",
            "Відпрацьовано людино-годин",
            "Табель за квартал",
            "hours",
        ),
    ],
}

# correspondent accounts of the debit of 661 that are expenses (ZP-1)
EXPENSE_CORR_PREFIXES = ("15", "23", "91", "92", "93", "94", "80", "81", "82", "83", "84", "85", "86", "87", "88", "89")

REVENUE_F2_LINE = "2000"
COST_OF_SALES_F2_LINE = "2050"

# kinds of employment counted as staff (штатні): civil-law contractors are not
NON_STAFF_EMPLOYMENT = ("civil_contract",)


def rows_of(kind_code) -> list[tuple[str, str, str, str]]:
    return FORM_ROWS[kind_code]
