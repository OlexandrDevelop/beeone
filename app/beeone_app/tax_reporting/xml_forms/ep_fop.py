# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The XML of the single tax declaration of an individual entrepreneur (наказ МФУ № 578 у ред. № 57 від 31.01.2025;
СКЗ: v09 / v07 for the periods from 01.01.2025, no end date). Since 2025 the one form has two electronic codes:
F0103309 — the 3rd group (the period is a quarter, cumulative: PERIOD_TYPE 2–5), F0103407 — the 1st and 2nd groups (the
period is the year only). A declaration with a 3rd group section is F0103309, one of the groups 1–2 only is F0103407.

The lines are those of the blank (blanks/forms/ep_fop.py): II group 1 (R02G1–4, 01, 02), III group 2 (R03G1–4, 03, 04),
IV group 3 (05–07), V the tax (08–14), the number of employees (9 — HNACTL), the KVED of the activity (10 — table 1).
The military levy of the single tax payers (from 2025, пп. 16¹ підрозд. 10 розд. XX ПКУ) the blank does not print; it
is added here from the dated tax parameters (a missing one is an XmlExportError, T-3039): groups 1–2 — the months of the group (R08G1–12) and the levy (22 = months ×
`military_levy_ep12_share` % of the minimal wage on 1 January), group 3 — 23 the levy of the period (the cumulative
income × `military_levy_ep3_rate` %), 24 of the previous period, 25 to pay.

The appendix 1 (ЄСВ of the entrepreneur: F0133109 with the quarterly, F0134107 with the annual declaration) goes with
the declaration when the posted «Розрахунок ЄСВ ФОП за себе» (SSC Self Calculation) have months in the period — the
months of the quarter for the 3rd group, of the year for the groups 1–2: section 9 a month (G2 the base, G3 the rate, G4
the contribution), «Усього», the category code 6 (8.1); its total is line 21 of the declaration (HD1 — the appendix).
A correcting declaration (HZU) fills section VI: 15 to pay of the corrected declaration (its line 14), 16 to pay of this
one, 17 the increase, 18 the decrease, 19 the fine of 3 % of the increase (19 G1; пп. «а» п. 50.1 ПКУ); the military levy
26 (line 25 of the corrected one), 27 (of this one), 28 / 29 (1С КУП: 29 = 27 − 26, negative); and section 10 of the
appendix (1 the contribution of the corrected declaration, 2 of this one, 3 the increase, 4 the decrease). The fine
interest (20, the appendix 10.5) is not calculated. Not formed: the appendix 2 (the minimal tax liability).
"""

import calendar
import re
from datetime import date

import frappe
from frappe import _
from frappe.utils import flt, getdate

from beeone_app.tax_reporting.xml_export import Document, XmlExportError
from beeone_app.tax_reporting.xml_forms import profit_return as common

QUARTERLY = [("2025-01-01", ("F01", "033", "09"), ("F01", "331", "09"))]
ANNUAL = [("2025-01-01", ("F01", "034", "07"), ("F01", "341", "07"))]
SSC_CATEGORY = 6  # «фізична особа — підприємець на спрощеній системі оподаткування» (footnote 11 of the appendix 1)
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


def _levy_parameter(name, doc, on):
    """A tax parameter of the levy lines; a missing one stops the export with its name (no silent empty line)."""
    from beeone_app.company.tax_parameters import tax_parameter

    value = tax_parameter(name, doc.organization, on)
    if value is None:
        raise XmlExportError(_("Не задано параметр податків „{0}“ на {1}: військовий збір не можна розрахувати. "
                               "Додайте запис у регістр «Параметри податків».").format(name, on.strftime("%d.%m.%Y")))
    return flt(value)


def military_levy(doc, groups):
    """The military levy lines of the single tax payer (none before 2025); a missing dated parameter is an error."""
    from beeone_app.company.policy import policy_on_date

    end = getdate(doc.period_to)
    if end.year < 2025:
        return {}
    out = {}
    if 3 in groups:
        rate = _levy_parameter("military_levy_ep3_rate", doc, end)
        total = round(groups[3].get("4", 0) * rate / 100, 2)
        previous = round(groups[3].get("5", 0) * rate / 100, 2)
        out.update({"R023G3": total, "R024G3": previous or None, "R025G3": round(total - previous, 2)})
    if 1 in groups or 2 in groups:
        january = date(end.year, 1, 1)
        months = []
        for month in range(1, end.month + 1):
            policy = policy_on_date(doc.organization, date(end.year, month, calendar.monthrange(end.year, month)[1]))
            if policy and policy.tax_system in ("simplified_1", "simplified_2"):
                months.append(month)
        if not months:  # no dated policy: the months the report counted
            count = int(max(groups.get(g, {}).get("2", 0) for g in (1, 2) if g in groups))
            months = list(range(1, count + 1))
        out.update({f"R08G{m}": 1 for m in months})
        if months:
            share, wage = _levy_parameter("military_levy_ep12_share", doc, january), _levy_parameter("min_wage", doc, january)
            out["R022G3"] = round(len(months) * wage * share / 100, 2)
    return {k: v for k, v in out.items() if v is not None}


def ssc_months(doc, quarterly):
    """{month number: (base, rate, contribution)} of the posted SSC Self Calculation months of the period."""
    end = getdate(doc.period_to)
    first = date(end.year, end.month - 2 if quarterly else 1, 1)
    rows = frappe.db.sql(
        """select m.month, m.base, m.rate, m.amount from "tabSSC Self Calculation Month" m
        join "tabSSC Self Calculation" s on s.name = m.parent
        where s.docstatus = 1 and s.organization = %s and m.month >= %s and m.month <= %s and coalesce(m.exempt, 0) = 0
        order by m.month""", (doc.organization, first, end), as_dict=True)
    out = {}
    for row in rows:
        month = getdate(row.month).month
        base, rate, amount = out.get(month, (0.0, 0.0, 0.0))
        out[month] = (round(base + flt(row.base), 2), max(rate, flt(row.rate)), round(amount + flt(row.amount), 2))
    return {m: v for m, v in out.items() if v[2]}


def ssc_values(months):
    """Section 9 of the appendix 1: the months, «Усього» of the base (G2) and of the contribution (G4)."""
    out = {}
    for month, (base, rate, amount) in sorted(months.items()):
        out.update({f"R09{month}G2": base, f"R09{month}G3": rate, f"R09{month}G4": amount})
    out["R09G2"] = round(sum(v[0] for v in months.values()), 2)
    out["R09G4"] = round(sum(v[2] for v in months.values()), 2)
    return out


def _difference(before, after, up, down, negative_down=False):
    increase, decrease = round(max(after - before, 0), 2), round(max(before - after, 0), 2)
    return {up: increase, down: -decrease if negative_down else decrease}


def correction(doc, body, quarterly):
    """Section VI of a correcting declaration and section 10 of its appendix 1: {"main": …, "appendix": …}."""
    from beeone_app.tax_reporting.blanks.forms import ep_fop as blank

    corrected = common.corrected_report(doc)
    before = common.numbers(blank.form_values(corrected))
    before_levy = military_levy(corrected, groups_of(corrected))
    # the corrected declaration keeps no lines of the appendix: its contribution is the one of the SSC Self
    # Calculation documents as they are posted now (a corrected base is a new posting of those documents)
    before_ssc = ssc_values(ssc_months(corrected, quarterly))["R09G4"]
    main = {"R015G3": before.get("R014G3", 0), "R016G3": body.get("R014G3", 0)}
    main.update(_difference(main["R015G3"], main["R016G3"], "R017G3", "R018G3"))
    if main["R017G3"]:
        main.update({"R019G1": 3, "R019G3": round(main["R017G3"] * 3 / 100, 2)})
    if "R025G3" in body or "R025G3" in before_levy:
        main.update({"R026G3": before_levy.get("R025G3", 0), "R027G3": body.get("R025G3", 0)})
        main.update(_difference(main["R026G3"], main["R027G3"], "R028G3", "R029G3", negative_down=True))
    appendix = {"R0101G3": before_ssc, "R0102G3": body.get("R021G3", 0)}
    appendix.update(_difference(appendix["R0101G3"], appendix["R0102G3"], "R0103G3", "R0104G3"))
    return {"main": main, "appendix": appendix}


def documents(doc):
    from beeone_app.tax_reporting.blanks.forms import ep_fop as blank

    groups = groups_of(doc)
    if not groups:
        raise XmlExportError(_("У звіті немає рядків груп єдиного податку"))
    quarterly = 3 in groups
    form, ssc_form = common.version(doc, QUARTERLY if quarterly else ANNUAL, "F0103309" if quarterly else "F0103407")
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
    months = ssc_months(doc, quarterly)
    ssc = ssc_values(months) if months else {}
    if ssc:
        body.update({"R021G3": ssc["R09G4"], "HD1": 1})  # «До декларації додається: додаток 1»
    fixes = correction(doc, body, quarterly) if common.is_correcting(doc) else {}
    body.update(fixes.get("main") or {})
    signer = common.signers(doc, head_required=False, chief_accountant=False)
    body.update({"HFILL": common.fill_date(doc), "HBOS": signer.get("HBOS") or name})
    out = [Document(*form, body, head={"C_DOC_VER": str(int(form[2]))}, title=_("Декларація платника єдиного податку — ФОП"))]
    if ssc:
        appendix = {common.type_mark(doc): 1, "HTIN": tin, "HNAME": name, mark: 1, "HZY": body["HZY"],
                    **common.correction_marks(doc, mark), "HKVED": code, "R081G1": SSC_CATEGORY, **ssc,
                    **(fixes.get("appendix") or {}), "HBOS": body["HBOS"]}
        out.append(Document(*ssc_form, appendix, head={"C_DOC_VER": str(int(ssc_form[2]))},
                            title=_("Додаток 1 до декларації платника єдиного податку — ФОП (ЄСВ)")))
    if quarterly:
        common.use_cumulative_period(doc)
    else:
        doc.periodicity = "year"
    return out
