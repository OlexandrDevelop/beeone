# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Декларація акцизного податку (1С: РегламентированныйОтчетДекларацияАкцизногоНалога).

HiveFirm keeps no excise goods records: the lines of the declaration are entered by hand (a manual value stays on
refill); the tax to pay is the sum of Д1 and Д2. For the payers of the excise tax only.
"""

import frappe

from beeone_app.tax_reporting.forms import common as c

# the lines of «Розділ Д» of the declaration (retail sellers of excise goods and producers / importers of tobacco) —
# the codes of the form, so the blank (blanks/forms/excise_return.py) prints them on their lines
LINES = [("Д1", "Податкові зобов'язання з реалізації суб'єктами господарювання роздрібної торгівлі (за кодами територій)"),
         ("Д2", "Податкові зобов'язання з реалізації тютюнових виробів, тютюну, рідин для електронних сигарет"),
         ("Д2.1", "у тому числі з реалізації виробниками"),
         ("Д2.2", "у тому числі з реалізації імпортерами")]


def execute(filters=None):
    frappe._dict(filters or {})
    return c.COLUMNS, [c.line(code, title, 0) for code, title in LINES]


def run_controls(filters):
    return [c.check("АП-1", "Показники введено вручну", False,
                    "Облік підакцизних товарів у HiveFirm не ведеться: введіть рядки декларації", warning=True)]
