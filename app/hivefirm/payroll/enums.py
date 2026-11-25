# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми «зарплата» (ZAR-001).

Усі перерахування зарплати існують в одному місці з англійськими ідентифікаторами
та англійськими мітками. DocType-и зарплати беруть варіанти Select звідси через options().
"""

from typing import List, Tuple

# 1. Вид кадрової операції
HR_OPERATION_KIND: list[tuple[str, str]] = [
    ("hire", "Hire"),
    ("transfer", "Transfer"),
    ("dismissal", "Dismissal"),
]

# 2. Тип зайнятості
EMPLOYMENT_TYPE: list[tuple[str, str]] = [
    ("main", "Main place of work"),
    ("part_time", "Part-time"),
    ("civil_contract", "Civil contract"),
]

# 3. Стан співробітника
EMPLOYEE_STATE: list[tuple[str, str]] = [
    ("working", "Working"),
    ("dismissed", "Dismissed"),
    ("not_hired", "Not hired"),
]

# 4. Тип графіка
SCHEDULE_TYPE: list[tuple[str, str]] = [
    ("five_day", "Five-day"),
    ("six_day", "Six-day"),
    ("shift", "Shift"),
    ("custom", "Custom"),
]

# 5. Позначка табеля
TIMESHEET_MARK: list[tuple[str, str]] = [
    ("worked", "Worked"),
    ("day_off", "Day off"),
    ("vacation", "Vacation"),
    ("sick", "Sick leave"),
    ("business_trip", "Business trip"),
    ("absent", "Absent"),
    ("idle", "Idle"),
]

# 6. Клас запису нарахувань
EARNING_CLASS: list[tuple[str, str]] = [
    ("accrual", "Accrual"),
    ("deduction", "Deduction"),
    ("employer_contribution", "Employer contribution"),
]

# 7. Спосіб розрахунку
CALC_METHOD: list[tuple[str, str]] = [
    ("fixed", "Fixed amount"),
    ("salary", "Salary by worked time"),
    ("hourly", "Hourly"),
    ("piecework", "Piecework"),
    ("sales_percent", "Sales percent"),
    ("percent_of_base", "Percent of base"),
    ("manual", "Manual"),
    ("indexation", "Indexation"),
    ("pit", "Personal income tax"),
    ("military_levy", "Military levy"),
    ("ssc", "Unified social contribution"),
]

# 8. Вид запису регістру нарахувань
PAYROLL_RECORD_KIND: list[tuple[str, str]] = [
    ("accrued", "Accrued"),
    ("withheld", "Withheld"),
    ("employer_contribution", "Employer contribution"),
]

# 9. Спосіб виплати
PAYOUT_METHOD: list[tuple[str, str]] = [
    ("cash", "Cash"),
    ("card", "Card"),
]

# 10. Стан платіжної відомості
PAYROLL_STATEMENT_STATE: list[tuple[str, str]] = [
    ("draft", "Draft"),
    ("approved", "Approved"),
    ("partially_paid", "Partially paid"),
    ("paid", "Paid"),
]

# 11. Стать
GENDER: list[tuple[str, str]] = [
    ("male", "Male"),
    ("female", "Female"),
]

# 12. Вид документа, що посвідчує особу
ID_DOCUMENT_KIND: list[tuple[str, str]] = [
    ("passport_book", "Passport (book)"),
    ("id_card", "ID card"),
    ("foreign_passport", "Foreign passport"),
    ("other", "Other"),
]

# Словник усіх 12 перерахувань
ENUMS: dict[str, list[tuple[str, str]]] = {
    "hr_operation_kind": HR_OPERATION_KIND,
    "employment_type": EMPLOYMENT_TYPE,
    "employee_state": EMPLOYEE_STATE,
    "schedule_type": SCHEDULE_TYPE,
    "timesheet_mark": TIMESHEET_MARK,
    "earning_class": EARNING_CLASS,
    "calc_method": CALC_METHOD,
    "payroll_record_kind": PAYROLL_RECORD_KIND,
    "payout_method": PAYOUT_METHOD,
    "payroll_statement_state": PAYROLL_STATEMENT_STATE,
    "gender": GENDER,
    "id_document_kind": ID_DOCUMENT_KIND,
}


def _get_enum(name: str) -> list[tuple[str, str]]:
    norm = str(name).lower().strip()
    if norm in ENUMS:
        return ENUMS[norm]
    raise KeyError(f"Unknown enum '{name}'")


def ids(name: str) -> list[str]:
    """Повертає список ідентифікаторів переліку."""
    return [item[0] for item in _get_enum(name)]


def options(name: str) -> str:
    """Повертає ідентифікатори через новий рядок для поля Select."""
    return "\n".join(ids(name))


def label(name: str, value: str) -> str:
    """Повертає англійську мітку для ідентифікатора переліку."""
    for ident, lbl in _get_enum(name):
        if ident == value:
            return lbl
    raise KeyError(f"Unknown value '{value}' for enum '{name}'")
