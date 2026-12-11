# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Ф5 «Примітки до річної фінансової звітності» (1С: РегламентированныйОтчетФорма5) — the sections BeeOne has the
data of: I «Нематеріальні активи», II «Основні засоби» (the cost, the wear, received, disposed, accrued for the year),
VIII «Запаси» (the balances by the kinds of stock), IX «Дебіторська заборгованість». The other sections of the form
(investments, contracts, biological assets…) are entered by hand. Thousands of hryvnias.
"""

import frappe
from frappe.utils import add_days, getdate

from beeone_app.tax_reporting.forms import common as c

INTANGIBLE, FIXED, STOCK, RECEIVABLES = "Ф5-I", "Ф5-II", "Ф5-VIII", "Ф5-IX"  # view.SECTION_TITLES
SECTION_NAMES = {INTANGIBLE: "Нематеріальні активи", FIXED: "Основні засоби"}
ASSETS = {INTANGIBLE: ("080", ["12"], ["133"]), FIXED: ("260", ["10", "11"], ["131", "132"])}
STOCK_LINES = [("800", "Сировина і матеріали", ["201", "206", "209"]), ("810", "Купівельні напівфабрикати та комплектуючі", ["202"]),
               ("820", "Паливо", ["203"]), ("830", "Тара і тарні матеріали", ["204"]),
               ("840", "Будівельні матеріали", ["205"]), ("850", "Запасні частини", ["207"]),
               ("860", "Матеріали сільськогосподарського призначення", ["208"]),
               ("870", "Поточні біологічні активи", ["21"]), ("880", "Малоцінні та швидкозношувані предмети", ["22"]),
               ("890", "Незавершене виробництво", ["23", "25", "91"]), ("900", "Готова продукція", ["26"]),
               ("910", "Товари", ["281", "282", "283", "284", "285"])]


def _movement(org, d1, d2, gross, wear):
    before = add_days(d1, -1)
    received = c.turnover(org, d1, d2, dr=gross) - _inner(org, d1, d2, gross)
    disposed = c.turnover(org, d1, d2, cr=gross) - _inner(org, d1, d2, gross)
    accrued = c.turnover(org, d1, d2, cr=wear) - _inner(org, d1, d2, wear)
    return [("1", "Залишок на початок року: первісна вартість", c.balance(org, gross, before)),
            ("2", "Залишок на початок року: знос (амортизація)", -c.balance(org, wear, before)),
            ("3", "Надійшло за рік", received), ("4", "Вибуло за рік: первісна вартість", disposed),
            ("5", "Нараховано амортизації за рік", accrued),
            ("6", "Залишок на кінець року: первісна вартість", c.balance(org, gross, d2)),
            ("7", "Залишок на кінець року: знос (амортизація)", -c.balance(org, wear, d2))]


def _inner(org, d1, d2, prefixes):
    """The turnover between the accounts of the group itself (a transfer of an asset from one subaccount to another)."""
    return c.turnover(org, d1, d2, dr=prefixes, cr=prefixes)


def compute(organization, date_from, date_to):
    d1, d2 = getdate(date_from), getdate(date_to)
    data = []
    for section, (code, gross, wear) in ASSETS.items():
        for column, title, value in _movement(organization, d1, d2, gross, wear):
            data.append(c.line(f"{code}.{column}", title, c.thousands(value), section))
    total = 0
    for code, title, accounts in STOCK_LINES:
        value = c.thousands(c.balance(organization, accounts, d2))
        total += value
        data.append(c.line(code, title, value, STOCK))
    data.append(c.line("920", "Разом запасів", total, STOCK))
    # as the balance counts them: the debit balances by the debtors (lines 1125 and 1155 of Ф1)
    from beeone_app.ledger.report.balance_sheet_f1.balance_sheet_f1 import F1_LINES
    from beeone_app.ledger.report.balance_sheet_f1.formulas import evaluate_columns

    f1 = evaluate_columns(F1_LINES, organization, d2)
    trade = c.thousands(f1["1125"]["closing"])
    other = c.thousands(f1["1155"]["closing"])
    # the lines of the form: 940, 950 at the end of the year; 951 the bad debts written off (Дт 38, 944 Кт 36, 37);
    # 960 the shortages and losses of the year (Дт 947) — the form has no total of the receivables
    d1, d2 = getdate(date_from), getdate(date_to)
    written_off = c.thousands(c.turnover(organization, d1, d2, dr=["38", "944"], cr=["36", "37"]))
    shortages = c.thousands(c.turnover(organization, d1, d2, dr=["947"]) - c.turnover(organization, d1, d2, dr=["947"], cr=["79"]))
    data += [c.line("940", "Дебіторська заборгованість за товари, роботи, послуги", trade, RECEIVABLES),
             c.line("950", "Інша поточна дебіторська заборгованість", other, RECEIVABLES),
             c.line("951", "Списано у звітному році безнадійної дебіторської заборгованості", written_off, RECEIVABLES),
             c.line("960", "Виявлено (списано) за рік нестач і втрат", shortages, RECEIVABLES)]
    return data


def execute(filters=None):
    f = frappe._dict(filters or {})
    return c.COLUMNS, compute(f.organization, f.date_from, f.date_to)


def run_controls(filters):
    f = frappe._dict(filters or {})
    values = {r["line_code"]: r["value"] for r in compute(f.organization, f.date_from, f.date_to)}
    out = []
    for section, (code, _g, _w) in ASSETS.items():
        diff = values[f"{code}.1"] + values[f"{code}.3"] - values[f"{code}.4"] - values[f"{code}.6"]
        out.append(c.check(f"Ф5-{code}", f"{SECTION_NAMES[section]}: на початок + надійшло − вибуло = на кінець", abs(diff) <= 1,
                           f"Різниця {diff} тис. грн", warning=True))
    return out
