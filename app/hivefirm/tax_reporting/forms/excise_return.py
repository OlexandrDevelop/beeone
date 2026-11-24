# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Декларація акцизного податку (1С: РегламентированныйОтчетДекларацияАкцизногоНалога).

HiveFirm keeps no excise goods records: the lines of the declaration are entered by hand (a manual value stays on
refill); the tax to pay is the line 4 the user gives. For the payers of the excise tax only.
"""

import frappe

from hivefirm.tax_reporting.forms import common as c

LINES = [("1", "Обсяг реалізованих підакцизних товарів (продукції), грн / одиниць"),
         ("2", "Сума податкових зобов'язань з акцизного податку, нарахованих за звітний період"),
         ("3", "Сума акцизного податку, що підлягає зменшенню (зарахуванню)"),
         ("4", "Сума податкового зобов'язання, що підлягає сплаті до бюджету")]


def execute(filters=None):
    frappe._dict(filters or {})
    return c.COLUMNS, [c.line(code, title, 0) for code, title in LINES]


def run_controls(filters):
    return [c.check("АП-1", "Показники введено вручну", False,
                    "Облік підакцизних товарів у HiveFirm не ведеться: введіть рядки декларації", warning=True)]
