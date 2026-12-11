# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The XML of the single tax declaration of a legal entity (3rd group): J0103509 (наказ МФУ № 578 у ред. № 57 від
31.01.2025; СКЗ: v09 for the periods from 01.01.2025, no end date). The main form only: the appendix J0135709 (the
minimal tax liability) is for the owners of agricultural land, BeeOne keeps no such data.

The lines 1, 2, 5–10, 12 are those of the blank (blanks/forms/ep_llc.py) in its column (3 — 3 % for a VAT payer, 4 —
5 %): the income over the limit is line 2, taxed at the double rate in line 7. Section V (the military levy, lines
19–25) is not written: its footnote 4 gives it to the payers of пп. 1.2, 1.3 п. 16¹ підрозд. 10 розд. XX ПКУ — the
entrepreneurs; a legal entity on the single tax is not a payer of the levy. A correcting declaration (HZU) fills
section IV: 13 the tax of the corrected declaration (its line 12), 14 the corrected tax (line 12 of this one), 15 the
increase, 16 the decrease, 17 the fine of 3 % of the increase (пп. «а» п. 50.1 ПКУ — the correcting declaration is
filed on its own). The declaration is cumulative: the quarter N is the N-th cumulative period (PERIOD_TYPE 2–5).
"""

import frappe
from frappe.utils import flt, getdate

from beeone_app.tax_reporting.xml_export import Document
from beeone_app.tax_reporting.xml_forms import profit_return as common

VERSIONS = [("2025-01-01", ("J01", "035", "09"))]
LINES = ("R001", "R002", "R005", "R006", "R007", "R008", "R009", "R010", "R012")


def sequence_in_year(doc):
    """HNY — the number of the declaration in the year: the filed ones of the year before it + 1."""
    filed = frappe.db.count("Regulated Report", {
        "organization": doc.organization, "report_kind": doc.report_kind, "year": doc.get("year") or getdate(
            doc.period_to).year, "status": ["in", ["sent", "accepted"]], "name": ["!=", doc.get("name") or ""],
        "period_to": ["<", doc.period_to],
    })
    return filed + 1


def correction(doc, values, column):
    """Section IV of a correcting declaration (only the column 3 of the form has it)."""
    from beeone_app.tax_reporting.blanks.forms import ep_llc as blank

    corrected = blank.form_values(common.corrected_report(doc))
    before = flt(common.number(next((v for k, v in corrected.items() if k.startswith("R012")), None)))
    after = flt(common.number(values.get("R012" + column)))
    increase, decrease = round(max(after - before, 0), 2), round(max(before - after, 0), 2)
    out = {"R013G3": before, "R014G3": after, "R015G3": increase, "R016G3": decrease}
    if increase:
        out["R017G3"] = round(increase * 3 / 100, 2)
    return out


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
    if common.is_correcting(doc):
        body.update(correction(doc, values, column))
    body.update({**common.signers(doc), "HFILL": common.fill_date(doc)})
    common.use_cumulative_period(doc)
    return [Document(*form, body, head={"C_DOC_VER": str(int(form[2]))}, title=frappe._("Декларація платника єдиного податку (юридична особа)"))]

