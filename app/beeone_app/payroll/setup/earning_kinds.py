# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Predefined Earning Deduction Kinds and their rates (ZAR-033); the rates of the earlier years are there for the history
of 1С (the advances and accruals of 2025, T-2546)."""

from unittest import mock

import frappe

DOCTYPE = "Earning Deduction Kind"
CONTROLLER = "beeone_app.payroll.doctype.earning_deduction_kind.earning_deduction_kind"

# code, title, class, method, calc_order, item predefined_id, tax, rates
PREDEFINED = (
    ("overtime_pay", "Оплата надурочних годин", "accrual", "fixed", 21, "payroll", None, ()),
    ("night_pay", "Доплата за нічні години", "accrual", "fixed", 22, "payroll", None, ()),
    ("holiday_pay", "Доплата за роботу у святкові та вихідні дні", "accrual", "fixed", 23, "payroll", None, ()),
    ("writ_deduction", "Утримання за виконавчим документом", "deduction", "manual", 95, None, None, ()),
    ("salary", "Оклад", "accrual", "salary", 10, "payroll", None, ()),
    ("hourly_pay", "Погодинна оплата", "accrual", "hourly", 10, "payroll", None, ()),
    ("piecework_pay", "Відрядна оплата", "accrual", "piecework", 10, "payroll", None, ()),
    ("sales_bonus", "Відсоток з продажів", "accrual", "sales_percent", 10, "payroll", None, ()),
    ("bonus", "Премія", "accrual", "manual", 10, "payroll", None, ()),
    ("vacation_pay", "Відпускні", "accrual", "manual", 10, "payroll", None, ()),
    ("sick_pay", "Лікарняні", "accrual", "manual", 10, "payroll", None, ()),
    # T-2559: the benefits paid by the Pension Fund (лікарняний.md); the item is not used by ЗП-1 (Дт 377)
    ("sick_pay_fund", "Допомога з ТН за рахунок ПФУ", "accrual", "manual", 10, "payroll", None, ()),
    ("maternity_pay", "Допомога у зв'язку з вагітністю та пологами", "accrual", "manual", 10, "payroll", None, ()),
    # T-2560: the payments of a dismissal (кадрове-переміщення.md, «Компенсація при звільненні»)
    ("vacation_comp", "Компенсація невикористаної відпустки", "accrual", "manual", 10, "payroll", None, ()),
    ("severance_pay", "Вихідна допомога", "accrual", "manual", 10, "payroll", None, ()),
    # T-2561: the pay of the days of a business trip by the average (відрядження.md)
    ("business_trip_pay", "Оплата за час відрядження", "accrual", "manual", 10, "payroll", None, ()),
    ("indexation", "Індексація зарплати", "accrual", "indexation", 20, "payroll", None, ()),
    # T-2597: ст. 3-1 Закону «Про оплату праці» (нарахування-зарплати.md, А4а)
    ("holiday_bonus", "Премія до святкових і ювілейних дат", "accrual", "manual", 10, "payroll", None, ()),
    ("min_wage_topup", "Доплата до мінімальної заробітної плати", "accrual", "fixed", 30, "payroll", None, ()),
    ("pit", "ПДФО", "deduction", "pit", 80, None, "pit",
     ({"valid_from": "2015-01-01", "rate_percent": 18}, {"valid_from": "2026-01-01", "rate_percent": 18})),
    (
        "military_levy",
        "Військовий збір",
        "deduction",
        "military_levy",
        80,
        None,
        "military_levy",
        (
            {"valid_from": "2014-08-03", "rate_percent": 1.5},
            {"valid_from": "2024-12-01", "rate_percent": 5},
            {"valid_from": "2026-01-01", "rate_percent": 5},
        ),
    ),
    (
        "ssc",
        "ЄСВ роботодавця",
        "employer_contribution",
        "ssc",
        100,
        "social_contributions",
        "ssc",
        (
            {"valid_from": "2025-01-01", "rate_percent": 22, "min_base": 8000, "max_base": 160000},
            {"valid_from": "2026-01-01", "rate_percent": 22, "min_base": 8647, "max_base": 172940},
        ),
    ),
    # T-2738: ЄСВ за працівника з інвалідністю (ст. 8 Закону № 2464-VI) — вибирається в кадровому наказі (ТЧ «Нарахування»),
    # як «ВзносыФОТ» 1С; без мінімальної бази
    (
        "ssc_disabled",
        "ЄСВ роботодавця за осіб з інвалідністю",
        "employer_contribution",
        "ssc",
        100,
        "social_contributions",
        "ssc",
        (
            {"valid_from": "2025-01-01", "rate_percent": 8.41, "min_base": 0, "max_base": 160000},
            {"valid_from": "2026-01-01", "rate_percent": 8.41, "min_base": 0, "max_base": 172940},
        ),
    ),
)


# accruals without PIT and military levy: the maternity benefit (ПКУ п. 165.1.1)
NOT_TAXABLE = ("maternity_pay",)
# accruals without ЄСВ: the severance pay (ПКМУ № 1170, the list of payments without ЄСВ)
NOT_IN_SSC_BASE = ("severance_pay",)
# accruals left out of the sum compared with the minimum wage (ст. 3-1 Закону «Про оплату праці», T-2597)
MIN_WAGE_EXCLUDED = (
    "overtime_pay",
    "night_pay",
    "holiday_pay",
    "holiday_bonus",
    "vacation_pay",
    "sick_pay",
    "sick_pay_fund",
    "maternity_pay",
    "vacation_comp",
    "severance_pay",
    "business_trip_pay",
    "min_wage_topup",
)

# T-2829: accruals left out of the average pay of a vacation (ПКМУ № 100, п. 3: benefits, compensation, severance pay);
# T-3041: and the one-off bonus for the holidays and anniversaries
AVERAGE_EXCLUDED = ("sick_pay", "sick_pay_fund", "maternity_pay", "vacation_comp", "severance_pay", "holiday_bonus")


def _item(predefined_id):
    name = frappe.db.get_value("Income Expense Item", {"predefined_id": predefined_id}, "name")
    if not name:
        frappe.throw(f"Predefined Income Expense Item «{predefined_id}» is missing")
    return name


def ensure_predefined_kinds():
    """Create the missing predefined kinds; an existing kind is never overwritten."""
    # Frappe does not run patches on a fresh install: make sure the sources (FIN-530, BUH-023) exist; all idempotent
    # the helper, not the patch's execute(): no commit here, the caller (patch, migrate, test) owns the transaction
    from beeone_app.finance.patches.create_predefined_items import ensure_predefined_items as create_predefined_items
    from beeone_app.ledger.install import install_accounts_class56, install_tax_kinds

    if not all(frappe.db.exists("Tax Kind", tax) for tax in ("pit", "military_levy", "ssc")):
        install_accounts_class56()
        install_tax_kinds()
    create_predefined_items()

    for code, title, earning_class, method, order, item, tax, rates in PREDEFINED:
        if frappe.db.exists(DOCTYPE, code):
            continue
        doc = frappe.get_doc(
            {
                "doctype": DOCTYPE,
                "code": code,
                "title": title,
                "earning_class": earning_class,
                "calc_method": method,
                "calc_order": order,
                "is_predefined": 1,
                "is_taxable": 1 if earning_class == "accrual" and code not in NOT_TAXABLE else 0,
                "in_ssc_base": 1 if earning_class == "accrual" and code not in NOT_IN_SSC_BASE else 0,
                "min_wage_excluded": 1 if code in MIN_WAGE_EXCLUDED else 0,
                "average_excluded": 1 if code in AVERAGE_EXCLUDED else 0,
                "income_expense_item": _item(item) if item else None,
                "tax": tax,
                "rates": [dict(row) for row in rates],
            }
        )
        # hourly / piecework kinds must exist whatever the options are
        with mock.patch(f"{CONTROLLER}.is_enabled", return_value=True):
            doc.insert(ignore_permissions=True)


def add_missing_rates():
    """Add to the existing predefined kinds the rate rows of PREDEFINED they do not have (by `valid_from`); the existing
    rows are never changed."""
    for code, _title, _class, _method, _order, _item_id, _tax, rates in PREDEFINED:
        if not rates or not frappe.db.exists(DOCTYPE, code):
            continue
        doc = frappe.get_doc(DOCTYPE, code)
        have = {str(row.valid_from) for row in doc.get("rates") or []}
        missing = [row for row in rates if row["valid_from"] not in have]
        if not missing:
            continue
        for row in missing:
            doc.append("rates", dict(row))
        doc.rates.sort(key=lambda row: str(row.valid_from))
        for index, row in enumerate(doc.rates, 1):
            row.idx = index
        doc.flags.ignore_permissions = True
        with mock.patch(f"{CONTROLLER}.is_enabled", return_value=True):
            doc.save()
