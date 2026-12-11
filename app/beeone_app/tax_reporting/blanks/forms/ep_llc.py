# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The single tax declaration of a legal entity (3rd group) on its blank (наказ МФУ № 578: ред. 2023 — 1С
РасчетЕдиногоНалога «ФормаОтчета2023»; ред. 2025 with section V «Військовий збір» — «ФормаОтчета2025УФ», blank
ep_llc_2025; section V is filled by the payers of пп. 1.2, 1.3 п. 16¹ підрозд. 10 розд. XX ПКУ — entrepreneurs only, so a
legal entity leaves it empty): the lines are cumulative from the beginning of the year, the column is the rate
(3 — 3 % for a VAT payer, 4 — 5 %).

The lines of the report (ep_llc_return): 1 VAT payer, 2 income cumulative, 3 income of the previous periods, 4 income of
the quarter, 5 rate, 6 tax of the quarter, 7 paid, 8 to pay, 9 employees, 10 income over the limit.
"""

from beeone_app.tax_reporting.blanks.forms import _common as c


def form_values(doc):
    from beeone_app.tax_reporting.blanks.forms.ep_fop import split_excess

    r = c.rows(doc)
    rate = c.value(r, "5")
    column = "G3" if rate and rate <= 3 else "G4"
    cumulative, previous, excess = c.value(r, "2"), c.value(r, "3"), c.value(r, "10")
    # the income over the limit is line 2 of the form, taxed at the double rate (line 7 = (2 + 3 + 4) × С × 2,
    # ПКУ ст. 293.5); line 1 is the rest of the income, taxed at the rate (line 6)
    base, excess, previous_base, previous_excess = split_excess(cumulative, previous, excess)
    tax, double = round(base * rate / 100, 2), round(excess * rate * 2 / 100, 2)
    tax_total = round(tax + double, 2)
    tax_previous = round(round(previous_base * rate / 100, 2) + round(previous_excess * rate * 2 / 100, 2), 2)
    out = {
        f"R001{column}": c.m(base),                # 1 the income of the period at the rate (cumulative)
        f"R002{column}": c.m(excess),              # 2 the income over the limit
        f"R005{column}": c.m(cumulative),          # 5 the total income (1 + 2 + 3 + 4)
        f"R006{column}": c.m(tax),                 # 6 the tax (line 1 × rate)
        f"R007{column}": c.m(double),              # 7 the tax at the double rate ((2 + 3 + 4) × rate × 2)
        f"R008{column}": c.m(tax_total),           # 8 the total tax of the period (6 + 7)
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


def pages(doc, head):
    """The 2025 blank (наказ № 578 у ред. 2025) from the periods of 2025, else the 2023 one."""
    if int(c.year(doc) or 0) >= 2025:
        sheet = c.sheet("ep_llc_2025", 0)
        if sheet:
            # section V (the military levy) stays empty: a legal entity is not its payer (docs › Військовий збір)
            return [(sheet, {**header(doc, head, "_"), **form_values(doc)}, {})]
    sheet = c.sheet("ep_llc", 0)
    return [(sheet, {**header(doc, head), **form_values(doc)}, {})] if sheet else []
