# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The VAT return on its blank (наказ МФУ № 21 у редакції наказу № 400 від 09.08.2024; the form ДекларацияНДС
«ФормаОтчета2024» of 1С): the declaration and the appendix Д1 «Відомості про суми податку на додану вартість, зазначені у
податкових накладних…» with the tax invoices of the report — table 1.1 (issued), 1.2 (their adjustments), 2.1
(received), 2.2 (their adjustments); a rate column by the VAT of the invoice."""

import json

from frappe.utils import flt, getdate

from beeone_app.tax_reporting.blanks import render, values

DECLARATION, APPENDIX_1 = 0, 2
NON_PAYER_TIN = "100000000000"  # the conventional TIN of a buyer who is not a VAT payer (Порядок заповнення ПН)
RATES = ((0.2, "basic"), (0.14, "r14"), (0.07, "r7"))


def _rate(base, vat):
    if not flt(base):
        return "basic"
    ratio = flt(vat) / flt(base)
    return min(RATES, key=lambda r: abs(r[0] - ratio))[1]


def _invoices(doc):
    rows = [json.loads(r.data or "{}") for r in doc.get("appendix_rows") or [] if r.appendix_code in ("D1", "Д1")]
    return sorted(rows, key=lambda r: (r.get("invoice_date") or "", str(r.get("invoice_number") or "")))


def _issued(rows):
    """Tables 1.1 / 1.2: buyer TIN, date, number, the base, the VAT in the column of its rate."""
    out, totals = [], {"G6": 0.0, "G7": 0.0, "G8": 0.0, "G9": 0.0}
    for r in rows:
        rate = _rate(r.get("base"), r.get("vat"))
        column = {"basic": "G7", "r7": "G8", "r14": "G9"}[rate]
        out.append({"G2": NON_PAYER_TIN if r.get("non_payer") or not r.get("tin") else r["tin"],
                    "G3D": _date(r.get("invoice_date")), "G4S": str(r.get("invoice_number") or ""),
                    "G6": values.money(r.get("base")), column: values.money(r.get("vat"))})
        totals["G6"] += flt(r.get("base"))
        totals[column] += flt(r.get("vat"))
    return out, totals


def _received(rows):
    """Tables 2.1 / 2.2: supplier TIN, the period of the invoice (month, year), the base, the VAT by rate and in all."""
    out, totals = [], {"G6": 0.0, "G7": 0.0, "G8": 0.0, "G9": 0.0, "G10": 0.0}
    for r in rows:
        rate = _rate(r.get("base"), r.get("vat"))
        column = {"basic": "G7", "r7": "G8", "r14": "G9"}[rate]
        day = getdate(r["invoice_date"]) if r.get("invoice_date") else None
        out.append({"G2": r.get("tin") or "", "G31": f"{day.month:02d}" if day else "", "G32": str(day.year) if day else "",
                    "G6": values.money(r.get("base")), column: values.money(r.get("vat")), "G10": values.money(r.get("vat"))})
        totals["G6"] += flt(r.get("base"))
        totals[column] += flt(r.get("vat"))
        totals["G10"] += flt(r.get("vat"))
    return out, totals


def _received_adjustments(rows):
    out, totals = [], {"G4": 0.0, "G5": 0.0, "G6": 0.0, "G7": 0.0, "G8": 0.0}
    for r in rows:
        rate = _rate(r.get("base"), r.get("vat"))
        column = {"basic": "G5", "r7": "G6", "r14": "G7"}[rate]
        day = getdate(r["invoice_date"]) if r.get("invoice_date") else None
        out.append({"G2": r.get("tin") or "", "G311": f"{day.month:02d}" if day else "", "G312": str(day.year) if day else "",
                    "G4": values.money(r.get("base")), column: values.money(r.get("vat")), "G8": values.money(r.get("vat"))})
        totals["G4"] += flt(r.get("base"))
        totals[column] += flt(r.get("vat"))
        totals["G8"] += flt(r.get("vat"))
    return out, totals


def _date(value):
    return getdate(value).strftime("%d.%m.%Y") if value else ""


def pages(doc, head):
    blank = render.load("vat_return")
    sheets = blank["sheets"]
    rows = _invoices(doc)
    declaration = {**head, **values.lines(doc, sheets[DECLARATION])}
    out = []
    if rows:
        declaration["HD1"] = "X"
    out.append((sheets[DECLARATION], declaration, {}))
    if not rows:
        return out
    supply = [r for r in rows if r.get("section") == "supply"]
    purchase = [r for r in rows if r.get("section") == "purchase"]
    t111, s111 = _issued([r for r in supply if not r.get("adjustment")])
    t121, s121 = _issued([r for r in supply if r.get("adjustment")])
    t21, s21 = _received([r for r in purchase if not r.get("adjustment")])
    t22, s22 = _received_adjustments([r for r in purchase if r.get("adjustment")])
    appendix = dict(head)
    for prefix, sums in (("R0111", s111), ("R0121", s121), ("R021", s21), ("R022", s22)):
        for column, total in sums.items():
            appendix[f"{prefix}{column}"] = values.money(total)
    tables = {prefix: data for prefix, data in (("T111", t111), ("T121", t121), ("T21", t21), ("T22", t22)) if data}
    out.append((sheets[APPENDIX_1], appendix, tables))
    return out
