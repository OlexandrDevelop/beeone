# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The single tax declaration of a legal entity (3rd group) on its blank (наказ МФУ № 578: ред. 2023 — 1С
РасчетЕдиногоНалога «ФормаОтчета2023»; ред. 2025 with section V «Військовий збір» — «ФормаОтчета2025УФ», blank
ep_llc_2025): the lines are cumulative from the beginning of the year, the column is the rate
(3 — 3 % for a VAT payer, 4 — 5 %).

The lines of the report (ep_llc_return): 1 VAT payer, 2 income cumulative, 3 income of the previous periods, 4 income of
the quarter, 5 rate, 6 tax of the quarter, 7 paid, 8 to pay, 9 employees, 10 income over the limit.
"""

from beeone_app.tax_reporting.blanks.forms import _common as c


def form_values(doc):
    r = c.rows(doc)
    rate = c.value(r, "5")
    column = "G3" if rate and rate <= 3 else "G4"
    cumulative, previous, excess = c.value(r, "2"), c.value(r, "3"), c.value(r, "10")
    tax_total = round(cumulative * rate / 100, 2)
    tax_previous = round(previous * rate / 100, 2)
    out = {
        f"R001{column}": c.m(cumulative),          # 1 the income of the period (cumulative)
        f"R002{column}": c.m(excess),              # 2 the income over the limit
        f"R005{column}": c.m(cumulative),          # 5 the total income (1 + 3 + 4)
        f"R006{column}": c.m(tax_total),           # 6 the tax (line 1 × rate)
        f"R008{column}": c.m(tax_total),           # 8 the total tax of the period
        f"R009{column}": c.m(tax_previous),        # 9 the tax of the previous period
        f"R010{column}": c.m(tax_total - tax_previous),  # 10 the tax of the quarter to pay
        f"R012{column}": c.m(tax_total - tax_previous),  # 12 the total to pay (10 + 11; 11 — the farmers' minimum)
    }
    return out


def header(doc, head, sep=""):
    """The title part; `sep` — «_» in the boxes of the 2025 blank (HTIN_1…), nothing in the 2023 one (HTIN1…)."""
    org = c.organization(doc)
    v = {c.type_mark(doc): c.X, c.period_mark(doc): c.X, "HNAME": head.get("HNAME"), "HLOC": org.legal_address or "",
         "HEMAIL": org.email or "", "HSTI": head.get("HSTI") or "", "HBOS": head.get("HBOS"), "HBUH": head.get("HBUH")}
    c.digits("HZY", c.year(doc), 4, v, sep)
    c.digits("HTIN", org.edrpou or org.rnokpp or "", 8, v, sep)
    c.digits("HKVED", (org.main_kved or "").replace(".", ""), 7, v, sep)
    c.digits("HZIP", c.zip_code(org.legal_address), 5, v, sep)
    c.digits("HTEL", c.only_digits(org.phone)[-7:], 7, v, sep)
    c.persons(head, v, sep)
    for k in ("Д1", "Д2", "Д4", "Д5", "Д7", "Д8", "Д9", "Д10"):
        v[k.replace("Д", "Д" + sep) if sep else k] = head.get(k)
    return v


def military_levy(doc, column):
    """Section V of the 2025 blank (lines 19–21) — the same values as the XML (xml_forms/ep_llc.military_levy)."""
    from beeone_app.tax_reporting.xml_forms.ep_llc import military_levy as levy

    return {k: c.m(v) for k, v in levy(doc, column).items() if v is not None}


def pages(doc, head):
    """The 2025 blank (наказ № 578 у ред. 2025, section V «Військовий збір») from the periods of 2025, else the 2023 one."""
    if int(c.year(doc) or 0) >= 2025:
        sheet = c.sheet("ep_llc_2025", 0)
        if sheet:
            values = form_values(doc)
            column = "G3" if any(k.endswith("G3") for k in values) else "G4"
            return [(sheet, {**header(doc, head, "_"), **values, **military_levy(doc, column)}, {})]
    sheet = c.sheet("ep_llc", 0)
    return [(sheet, {**header(doc, head), **form_values(doc)}, {})] if sheet else []
