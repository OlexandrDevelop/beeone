# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The XML of the single tax declaration of an individual entrepreneur (наказ МФУ № 578 у ред. № 57 від 31.01.2025;
СКЗ: v09 / v07 for the periods from 01.01.2025, no end date). Since 2025 the one form has two electronic codes:
F0103309 — the 3rd group (the period is a quarter, cumulative: PERIOD_TYPE 2–5), F0103407 — the 1st and 2nd groups (the
period is the year only). A declaration with a 3rd group section is F0103309, one of the groups 1–2 only is F0103407.

The lines are those of the blank (blanks/forms/ep_fop.py): II group 1 (R02G1–4, 01, 02), III group 2 (R03G1–4, 03, 04),
IV group 3 (05–07), V the tax (08–14), the number of employees (9 — HNACTL), the KVED of the activity (10 — table 1).
The military levy of the single tax payers (from 2025, пп. 16¹ підрозд. 10 розд. XX ПКУ) the blank does not print; it
is added here from the dated tax parameters: groups 1–2 — the months of the group (R08G1–12) and the levy (22 = months ×
`military_levy_ep12_share` % of the minimal wage on 1 January), group 3 — 23 the levy of the period (the cumulative
income × `military_levy_ep3_rate` %), 24 of the previous period, 25 to pay.

Not formed: the appendix 1 (ЄСВ of the entrepreneur, F0133109 / F0134107) and 2 (the minimal tax liability), the
correction lines of a correcting declaration (15–21, 26–29).
"""

import calendar
import re
from datetime import date

import frappe
from frappe import _
from frappe.utils import flt, getdate

from beeone_app.tax_reporting.xml_export import Document, XmlExportError
from beeone_app.tax_reporting.xml_forms import profit_return as common

QUARTERLY = [("2025-01-01", ("F01", "033", "09"))]
ANNUAL = [("2025-01-01", ("F01", "034", "07"))]
BLANK_LINES = (
    "R02G1", "R02G2", "R02G3", "R02G4", "R001G3", "R002G3", "R03G1", "R03G2", "R03G3", "R03G4", "R003G3", "R004G3",
    "R005G3", "R006G3", "R007G3", "R008G3", "R009G3", "R010G3", "R011G3", "R012G3", "R013G3", "R0141G3", "R014G3",
)


def groups_of(doc):
    """{group number: the rows of its section} of the report."""
    out = {}
    for row in doc.get("rows") or []:
        if row.section:
            out.setdefault(row.section, {})[row.row_code] = flt(row.value)
    return {int(rows.get("1") or 0): rows for rows in out.values() if rows.get("1")}


def military_levy(doc, groups):
    """The military levy lines of the single tax payer (none before 2025 or without the dated parameters)."""
    from beeone_app.company.policy import policy_on_date
    from beeone_app.company.tax_parameters import tax_parameter

    end = getdate(doc.period_to)
    if end.year < 2025:
        return {}
    out = {}
    if 3 in groups:
        rate = tax_parameter("military_levy_ep3_rate", doc.organization, end)
        if rate is not None:
            total = round(groups[3].get("4", 0) * flt(rate) / 100, 2)
            previous = round(groups[3].get("5", 0) * flt(rate) / 100, 2)
            out.update({"R023G3": total, "R024G3": previous or None, "R025G3": round(total - previous, 2)})
    if 1 in groups or 2 in groups:
        january = date(end.year, 1, 1)
        share, wage = (tax_parameter(k, doc.organization, january) for k in ("military_levy_ep12_share", "min_wage"))
        months = []
        for month in range(1, end.month + 1):
            policy = policy_on_date(doc.organization, date(end.year, month, calendar.monthrange(end.year, month)[1]))
            if policy and policy.tax_system in ("simplified_1", "simplified_2"):
                months.append(month)
        if not months:  # no dated policy: the months the report counted
            count = int(max(groups.get(g, {}).get("2", 0) for g in (1, 2) if g in groups))
            months = list(range(1, count + 1))
        out.update({f"R08G{m}": 1 for m in months})
        if share is not None and wage is not None and months:
            out["R022G3"] = round(len(months) * flt(wage) * flt(share) / 100, 2)
    return {k: v for k, v in out.items() if v is not None}


def documents(doc):
    from beeone_app.tax_reporting.blanks.forms import ep_fop as blank

    groups = groups_of(doc)
    if not groups:
        raise XmlExportError(_("У звіті немає рядків груп єдиного податку"))
    quarterly = 3 in groups
    form = common.version(doc, QUARTERLY if quarterly else ANNUAL, "F0103309" if quarterly else "F0103407")[0]
    values = blank.form_values(doc)
    org = common.organization(doc)
    tin = re.sub(r"\D", "", org.rnokpp or "")
    if not re.fullmatch(r"\d{9,10}", tin):
        raise XmlExportError(_("У ФОП не вказано РНОКПП"))
    if not (org.legal_address or "").strip():
        raise XmlExportError(_("У ФОП не вказано податкову адресу"))
    code, title = common.kved(org)
    name = org.proprietor_name or org.full_name or org.title or doc.organization
    if quarterly:
        periodicity = common.cumulative_periodicity(doc)
    else:
        periodicity = "year"
    mark = common.PERIOD_MARKS[periodicity]
    body = {common.type_mark(doc): 1, mark: 1, "HZY": getdate(doc.period_to).year,
            **common.correction_marks(doc, mark), "HSTI": common.tax_office_name(doc), "HNAME": name,
            "HLOC": org.legal_address.strip(), **common.contacts(org), "HTIN": tin,
            "HNACTL": int(common.number(values.get("HNACTL")) or 0),
            "T1RXXXXG1S": {1: code}, "T1RXXXXG2S": {1: title}}
    body.pop("HZIP", None)  # the form has no postal code
    body.update(common.numbers(values, BLANK_LINES))
    body.update(military_levy(doc, groups))
    signer = common.signers(doc, head_required=False, chief_accountant=False)
    body.update({"HFILL": common.fill_date(doc), "HBOS": signer.get("HBOS") or name})
    if quarterly:
        common.use_cumulative_period(doc)
    else:
        doc.periodicity = "year"
    return [Document(*form, body, head={"C_DOC_VER": str(int(form[2]))}, title=_("Декларація платника єдиного податку — ФОП"))]
