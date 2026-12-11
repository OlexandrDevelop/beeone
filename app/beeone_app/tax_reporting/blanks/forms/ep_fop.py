# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The single tax declaration of an individual entrepreneur on its blank (наказ МФУ № 578 у ред. № 394 від 24.11.2022;
1С РасчетЕдиногоНалогаФизЛиц «ФормаОтчета2023»). The report (ep_fop_return) has the lines 1–15 per group of the year
(section = the group): 1 group, 2 months, 3 employees, 4 income cumulative, 5 income of the previous periods,
6 income of the quarter, 7 rate, 8 tax of the quarter, 9 group 1 a month, 10 group 2 a month, 11 tax of the year
(groups 1–2), 12 paid, 13 income by the VAT classes, 14 income over the limit, 15 to pay.

The form: II group 1 (monthly advances R02G1–4 by quarters, income 01, income at 15 % 02), III group 2 (R03G1–4, 03,
04), IV group 3 (05 at 3 %, 06 at 5 %, 07 at 15 %) — the income over the limit is in 02 / 04 / 07 only, never in the base
of the rate of the group (it is taxed at 15 % once, ПКУ ст. 293.4; 1С КУП: R005 = ДоходНДС without ПревышениеДохода), V tax: 08 total income, 09 tax at 15 %, 10 at 3 %, 11 at 5 %,
12 accrued for the period, 13 accrued for the previous period, 14.1 / 14 to pay.
"""

from beeone_app.tax_reporting.blanks.forms import _common as c


def split_excess(income, previous, over):
    """(income at the rate, its excess, previous income at the rate, its excess): the income over the limit (line 14 of
    the report, cumulative) is taxed only at 15 % (ПКУ ст. 293.4), the rate of the group applies to the rest; the limit
    is the income less its excess, the previous periods' excess is their income over the same limit."""
    if over <= 0:
        return income, 0.0, previous, 0.0
    limit = income - over
    previous_over = max(previous - limit, 0.0)
    return income - over, over, previous - previous_over, previous_over


def form_values(doc):
    groups = sorted({r.section for r in doc.get("rows") or [] if r.section})
    v, total_income, excess, accrued, accrued_previous = {}, 0.0, 0.0, 0.0, 0.0
    quarter = int(doc.get("period_number") or 4) if doc.get("periodicity") == "quarter" else 4
    for group in groups:
        r = c.rows(doc, group)
        number = int(c.value(r, "1") or 0)
        income, previous, over = c.value(r, "4"), c.value(r, "5"), c.value(r, "14")
        base, over, previous_base, previous_over = split_excess(income, previous, over)
        total_income += income
        excess += over
        if number == 1:
            v["R001G3"], v["R002G3"] = c.m(base), c.m(over)
            for q in range(1, quarter + 1):
                v[f"R02G{q}"] = c.m(c.value(r, "9"))
        elif number == 2:
            v["R003G3"], v["R004G3"] = c.m(base), c.m(over)
            for q in range(1, quarter + 1):
                v[f"R03G{q}"] = c.m(c.value(r, "10"))
        elif number == 3:
            rate = c.value(r, "7")
            v["R005G3" if rate and rate <= 3 else "R006G3"] = c.m(base)
            v["R007G3"] = c.m(over)
            tax = round(base * rate / 100, 2)
            v["R010G3" if rate and rate <= 3 else "R011G3"] = c.m(tax)
            accrued += tax
            accrued_previous += round(previous_base * rate / 100, 2) + round(previous_over * 0.15, 2)
    v["R008G3"] = c.m(total_income)
    tax15 = round(excess * 0.15, 2)
    v["R009G3"] = c.m(tax15)
    accrued += tax15
    v["R012G3"] = c.m(accrued)
    v["R013G3"] = c.m(accrued_previous)
    v["R0141G3"] = c.m(accrued - accrued_previous)
    v["R014G3"] = c.m(accrued - accrued_previous)
    staff = max([c.value(c.rows(doc, g), "3") for g in groups] or [0])
    v["HNACTL"] = str(int(staff)) if staff else ""
    return v


def header(doc, head, sep=""):
    """The title part; `sep` — «_» in the boxes of the 2025 blank (HTIN_1…, the KVED table T1RXXXXG1S_1), nothing in
    the 2023 one."""
    org = c.organization(doc)
    v = {c.type_mark(doc): c.X, c.period_mark(doc): c.X, "HNAME": head.get("HNAME"), "HLOC": org.legal_address or "",
         "HEMAIL": org.email or "", "HTEL": org.phone or "", "HSTI": head.get("HSTI") or "",
         "HBOS": head.get("HBOS") or head.get("HNAME"),
         ("T1RXXXXG1S_1" if sep else "T1R000001G1S"): org.main_kved or ""}
    c.digits("HZY", c.year(doc), 4, v, sep)
    c.digits("HTIN", org.rnokpp or org.edrpou or "", 10, v, sep)
    for k in ("Д1", "Д2", "Д4", "Д5", "Д7", "Д8", "Д9", "Д10"):
        v[k.replace("Д", "Д" + sep) if sep else k] = head.get(k)
    return v


def military_levy(doc):
    """Section VIII of the 2025 blank — the same values as the XML (xml_forms/ep_fop.military_levy): the monthly marks
    and line 22 of the groups 1–2, the lines 23–25 of the group 3."""
    from beeone_app.tax_reporting.xml_forms import ep_fop as xml

    out = {}
    for key, value in xml.military_levy(doc, xml.groups_of(doc)).items():
        out[key] = c.X if key.startswith("R08G") else c.m(value)
    return out


def pages(doc, head):
    """The 2025 blank (наказ № 578 у ред. 2025, section VIII «Військовий збір») from the periods of 2025, else the 2023 one."""
    if int(c.year(doc) or 0) >= 2025:
        sheet = c.sheet("ep_fop_2025", 0)
        if sheet:
            return [(sheet, {**header(doc, head, "_"), **form_values(doc), **military_levy(doc)}, {})]
    sheet = c.sheet("ep_fop", 0)
    return [(sheet, {**header(doc, head), **form_values(doc)}, {})] if sheet else []
