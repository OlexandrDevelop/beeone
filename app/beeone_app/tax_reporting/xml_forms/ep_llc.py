# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The XML of the single tax declaration of a legal entity (3rd group): J0103509 (наказ МФУ № 578 у ред. № 57 від
31.01.2025; СКЗ: v09 for the periods from 01.01.2025, no end date). The main form only: the appendix J0135709 (the
minimal tax liability) is for the owners of agricultural land, HiveFirm keeps no such data.

The lines 1, 2, 5, 6, 8, 9, 10, 12 are those of the blank (blanks/forms/ep_llc.py) in its column (3 — 3 % for a VAT
payer, 4 — 5 %). Section V (the military levy of the 3rd group, 1 % of the income from 2025 — пп. 1.2 п. 16¹ підрозд. 10
розд. XX ПКУ) the blank does not print: lines 19 (the levy of the period, cumulative = line 5 × rate), 20 (of the
previous period, the income of the previous periods × rate), 21 (to pay) are added here from the dated tax parameter
`military_levy_ep3_rate`, in the same column. The declaration is cumulative: the quarter N is the N-th cumulative period
(PERIOD_TYPE 2–5). Not formed: the correction lines (section IV, lines 22–25) of a correcting declaration.
"""

import frappe
from frappe.utils import flt, getdate

from beeone_app.tax_reporting.xml_export import Document
from beeone_app.tax_reporting.xml_forms import profit_return as common

VERSIONS = [("2025-01-01", ("J01", "035", "09"))]
LINES = ("R001", "R002", "R005", "R006", "R008", "R009", "R010", "R012")


def sequence_in_year(doc):
    """HNY — the number of the declaration in the year: the filed ones of the year before it + 1."""
    filed = frappe.db.count("Regulated Report", {
        "organization": doc.organization, "report_kind": doc.report_kind, "year": doc.get("year") or getdate(
            doc.period_to).year, "status": ["in", ["sent", "accepted"]], "name": ["!=", doc.get("name") or ""],
        "period_to": ["<", doc.period_to],
    })
    return filed + 1


def military_levy(doc, column):
    """Section V: {R019, R020, R021} of the column, None before 2025 or without the rate."""
    from beeone_app.company.tax_parameters import tax_parameter

    end = getdate(doc.period_to)
    if end.year < 2025:
        return {}
    rate = tax_parameter("military_levy_ep3_rate", doc.organization, end)
    if rate is None:
        return {}
    rows = {r.row_code: flt(r.value) for r in doc.get("rows") or []}
    total = round(rows.get("2", 0) * flt(rate) / 100, 2)
    previous = round(rows.get("3", 0) * flt(rate) / 100, 2)
    return {f"R019{column}": total, f"R020{column}": previous or None, f"R021{column}": round(total - previous, 2)}


def documents(doc):
    from beeone_app.tax_reporting.blanks.forms import ep_llc as blank

    (form,) = common.version(doc, VERSIONS, "J0103509")
    values = blank.form_values(doc)
    column = "G3" if "R001G3" in values else "G4"
    periodicity = common.cumulative_periodicity(doc)
    mark = common.PERIOD_MARKS[periodicity]
    body = {"HNY": sequence_in_year(doc), common.type_mark(doc): 1, mark: 1, "HZY": getdate(doc.period_to).year,
            **common.correction_marks(doc, mark), **common.legal_head(doc)}
    if body.get("HZU") and doc.get("correction_number"):
        body["HNUM_U"] = int(doc.correction_number)
    body.update(common.numbers(values, {line + column for line in LINES}))
    # the mandatory lines are written with a zero, as the form wants them (1, 5, 6, 8, 10, 12)
    for line in ("R001", "R005", "R006", "R008", "R010", "R012"):
        body.setdefault(line + column, 0)
    body.update({k: v for k, v in military_levy(doc, column).items() if v is not None})
    body.update({**common.signers(doc), "HFILL": common.fill_date(doc)})
    common.use_cumulative_period(doc)
    return [Document(*form, body, head={"C_DOC_VER": str(int(form[2]))}, title=frappe._("Декларація платника єдиного податку (юридична особа)"))]

