# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Фінансова звітність» — Ф1 «Баланс» and Ф2 «Звіт про фінансові результати» in one report (1С: Бухгалтерский баланс,
Отчет о финансовых результатах, Отчет малого предприятия, … сокращенный): the form (full, small Ф1-м/Ф2-м, micro
Ф1-мс/Ф2-мс) is the one of the accounting policy of the organization on the report date. The lines of Ф1 have the start
and the end of the period, of Ф2 the period and the same period of the previous year.
"""

import frappe

from beeone_app.ledger.report.balance_sheet_f1 import balance_sheet_f1 as f1
from beeone_app.ledger.report.income_statement_f2 import income_statement_f2 as f2
from beeone_app.tax_reporting.forms import common as c

F1, F2 = "Ф1", "Ф2"  # view.SECTION_TITLES


def _filters(f, unit="тис. грн"):
    return frappe._dict(organization=f.organization, report_date=str(f.date_to), unit=unit)


def execute(filters=None):
    f = frappe._dict(filters or {})
    data = []
    for row in f1.execute(_filters(f))[1]:
        if isinstance(row, dict) and row.get("line_code"):
            data.append({**row, "section": F1})
    for row in f2.execute(_filters(f, None))[1]:
        if isinstance(row, dict) and row.get("line_code"):
            data.append({**row, "section": F2, "line_code": row["line_code"]})
    return c.COLUMNS, data


def run_controls(filters):
    f = frappe._dict(filters or {})
    out = []
    for name, module in (("Ф1", f1), ("Ф2", f2)):
        try:
            if name == "Ф1":
                messages = module.get_checks(_filters(f))
            else:
                g = _filters(f, None)
                module.validate_filters(g)
                messages = module.checks.run(g, None)
        except Exception as e:  # a check that cannot run is a warning, not a stop
            messages = [str(e)]
        for n, message in enumerate(messages or [], 1):
            text = message.get("message") if isinstance(message, dict) else str(message)
            out.append(c.check(f"{name}-{n}", f"{name}: контроль форми", False, text, warning=True))
        if not messages:
            out.append(c.check(f"{name}-0", f"{name}: контрольні співвідношення форми", True))
    return out
