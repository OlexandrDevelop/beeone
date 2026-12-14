# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Ф4 «Звіт про власний капітал» on the blank of 1С (fin_equity): the table «Ф4» of the report (the generator
tax_reporting/forms/equity.py) in the columns of the form — 3 зареєстрований, 4 у дооцінках, 5 додатковий, 6 резервний,
7 нерозподілений прибуток, 8 неоплачений, 9 вилучений (both with a minus — in brackets), 10 всього; 4005 / 4010 are the
corrections of the opening balance by the change of the accounting policy / the correction of errors of the past years
(П(С)БО 6 п. 4, 8–9) and 4095 «Скоригований залишок» is 4000 + 4005 + 4010 + 4090, 4110 «Інший сукупний дохід» is the revaluation 4111."""

import json

from beeone_app.tax_reporting.blanks import render
from beeone_app.tax_reporting.blanks.forms import fin_common as fc
from beeone_app.tax_reporting.forms import equity

COLUMNS = {"registered": 3, "revaluation": 4, "additional": 5, "reserve": 6, "retained": 7, "unpaid": 8, "withdrawn": 9,
           "total": 10}


def _num(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def matrix(doc):
    rows = {}
    for r in doc.get("appendix_rows") or []:
        data = json.loads(r.data or "{}")
        if data.get("row"):
            rows[str(data["row"])] = data
    if not rows:
        start, end = fc.report_period(doc)
        rows = {code: {**values} for code, values in equity.matrix(doc.organization, start, end).items()}
    if "4000" in rows and "4095" not in rows:
        # a saved appendix without the adjustments: 4095 = 4000 + 4005 + 4010 + 4090, per column
        rows["4095"] = {key: sum(_num(rows.get(code, {}).get(key)) for code in ("4000", "4005", "4010", "4090"))
                        for key in COLUMNS}
    if "4111" in rows:
        rows.setdefault("4110", dict(rows["4111"]))
    return rows


def pages(doc, head):
    blank = render.load("fin_equity")
    if not blank or not blank.get("sheets"):
        return []
    sheet = fc.prepare(blank["sheets"][0])
    values = fc.header(doc, head, sheet)
    for code, data in matrix(doc).items():
        for key, column in COLUMNS.items():
            name = fc.visible(sheet, f"П{code}{column}", f"_П{code}{column}")
            if name and data.get(key) not in (None, ""):
                values[name] = fc.amount(data[key], 0)
    return [(sheet, values, {})]
