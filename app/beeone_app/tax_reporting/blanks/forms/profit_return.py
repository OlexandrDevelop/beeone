# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The corporate income tax declaration on its blank (наказ МФУ № 897 у ред. № 101 від 20.02.2023; 1С
ДекларацияОПрибыли «ФормаОтчета2024Кв2»), with the appendix РІ (differences) when there are differences.

The lines of the report (profit_tax_return, internal codes): 01–03 incomes, 04 total income, 05–07 expenses, 08 total
expenses, 09 financial result, 10 differences that increase, 11 differences that decrease (loss_used — the loss of the
previous years in it), 12 object, 13 tax at the rate, 14 reduction of the tax, 15 tax cumulative, 16 tax of the previous
reporting period of the year, 17 to pay / reduce, 18 loss of the previous years carried; av_1 … av_6 the appendix АВ,
av_prev the advance of the previous reporting period of the year.

The declaration: 01 income, 02 financial result, 03 РІ differences, 04 object, 06 tax (06 G1 — the rate), 16 ЗП
reduction, 17 tax for the period, 18 tax accrued for the previous reporting period of the year (its line 17), 19 tax to
pay, 20 АВ the advance on the dividends, 21 the advance of the previous period, 22 = 20 − 21. РІ: 01 total increasing,
02 total decreasing, 3.2.4 the loss of the previous years, 03 = 01 − 02. АВ: 1, 1.1–1.5, 2–5, 6 (6 G1 — the rate).
"""

from frappe.utils import flt

from beeone_app.tax_reporting.blanks.forms import _common as c

DECLARATION, AV, RI = 0, 6, 8  # the sheets of the blank: the declaration, the appendices АВ and РІ


def rate_of(doc, r):
    object_, tax = c.value(r, "12"), c.value(r, "13")
    if object_ > 0 and tax:
        return round(tax / object_ * 100)
    return 18


def form_values(doc):
    r = c.rows(doc)
    increase, decrease = c.value(r, "10"), c.value(r, "11")
    differences = increase - decrease
    v = {
        "R001G3": c.m(c.value(r, "04")),
        "R002G3": c.m(c.value(r, "09")),
        "R003G3": c.m(differences),
        "R004G3": c.m(c.value(r, "12")),
        "R006G1": str(rate_of(doc, r)),
        "R006G3": c.m(c.value(r, "13")),
        "R016G3": c.m(c.value(r, "14")),
        "R017G3": c.m(c.value(r, "15")),
        "R018G3": c.m(c.value(r, "16")),
        "R019G3": c.m(c.value(r, "17")),
    }
    advance, previous = c.value(r, "av_6"), c.value(r, "av_prev")
    if advance or previous:
        v.update({"R020G3": c.m(advance), "R021G3": c.m(previous), "R022G3": c.m(advance - previous)})
    return v


AV_LINES = (("R001G3", "av_1"), ("R011G3", "av_1_1"), ("R012G3", "av_1_2"), ("R013G3", "av_1_3"),
            ("R014G3", "av_1_4"), ("R015G3", "av_1_5"), ("R002G3", "av_2"), ("R003G3", "av_3"), ("R004G3", "av_4"),
            ("R005G3", "av_5"), ("R006G3", "av_6"))


def av_values(doc):
    """The appendix АВ, None when no dividends were paid in the period."""
    r = c.rows(doc)
    if not (c.value(r, "av_1") or c.value(r, "av_6")):
        return None
    v = {line: c.m(c.value(r, code)) for line, code in AV_LINES if c.value(r, code)}
    base, advance = c.value(r, "av_5"), c.value(r, "av_6")
    v["R006G1"] = str(round(advance / base * 100) if base and advance else rate_of(doc, r))
    return v


def ri_values(doc):
    r = c.rows(doc)
    increase, decrease = c.value(r, "10"), c.value(r, "11")
    if not (increase or decrease):
        return None
    loss = flt(r["loss_used"].value) if "loss_used" in r else 0.0
    return {"R001G3": c.m(increase), "R002G3": c.m(decrease), "R003G3": c.m(increase - decrease),
            "R0324G3": c.m(loss)}


def header(doc, head, appendix=False):
    org = c.organization(doc)
    v = {c.type_mark(doc): c.X, c.period_mark(doc): c.X, "HZY": c.year(doc), "HNAME": head.get("HNAME"),
         "HTIN": org.edrpou or org.rnokpp or "", "HLOC": org.legal_address or "", "HEMAIL": org.email or "",
         "HSTI": head.get("HSTI") or "", "HBOS": head.get("HBOS"), "HBUH": head.get("HBUH")}
    if appendix:
        return v
    c.digits("HKVED", (org.main_kved or "").replace(".", ""), 5, v, "_")
    c.digits("HZIP", c.zip_code(org.legal_address), 5, v, "_")
    c.digits("HTEL", c.only_digits(org.phone)[-10:], 10, v, "_")
    c.persons(head, v, "_")
    for k, src in zip(("Д_1", "Д_2", "Д_4", "Д_5", "Д_7", "Д_8", "Д_9", "Д_10"),
                      ("Д1", "Д2", "Д4", "Д5", "Д7", "Д8", "Д9", "Д10")):
        v[k] = head.get(src)
    return v


def pages(doc, head):
    declaration = c.sheet("profit_return", DECLARATION)
    if not declaration:
        return []
    values = {**header(doc, head), **form_values(doc)}
    ri, av = ri_values(doc), av_values(doc)
    if ri:
        values["HD6"] = c.X  # «Наявність додатків: РІ»
    if av:
        values["HD1"] = c.X  # «Наявність додатків: АВ»
    out = [(declaration, values, {})]
    if av:
        out.append((c.sheet("profit_return", AV), {**header(doc, head, appendix=True), **av}, {}))
    if ri:
        out.append((c.sheet("profit_return", RI), {**header(doc, head, appendix=True), **ri}, {}))
    return out
