# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Shared helpers of the form modules: the digit boxes, the period marks, the sheet of a blank, a value of a line."""

import copy
import re

import frappe
from frappe.utils import flt, getdate

from beeone_app.tax_reporting.blanks import render
from beeone_app.tax_reporting.blanks.values import money

X = "X"


def sheet(kind, index=0, last_row=None):
    """A sheet of the blank of the kind, its texts fitted to the page (fit); `last_row` crops the print area (a 1С sheet
    that holds the appendices below)."""
    data = render.load(kind)
    if not data or index >= len(data["sheets"]):
        return None
    out = copy.copy(data["sheets"][index])
    if last_row is not None:
        out["names"] = {**out["names"], "ОбластьПечатиПоВысоте": [-1, 0, -1, last_row]}
    return fit(out)


# the fitting of the texts lives in render (every blank of every kind gets it)
fit = render.fit


def digits(prefix, text, count, values, sep="", start=1):
    """The characters of `text` into the boxes «<prefix><sep>1…» (HTIN1…, HKVED_1…)."""
    for n, ch in enumerate((text or "")[:count]):
        values[f"{prefix}{sep}{n + start}"] = ch


def only_digits(text):
    return re.sub(r"\D", "", text or "")


def zip_code(address):
    found = re.search(r"\b(\d{5})\b", address or "")
    return found.group(1) if found else ""


def organization(doc):
    return frappe.db.get_value("Organization", doc.organization, ["full_name", "title", "edrpou", "rnokpp", "vat_number",
                                                                    "legal_address", "phone", "email", "main_kved"],
                               as_dict=True) or frappe._dict()


def period_mark(doc):
    """The box of the period of a declaration filed with a cumulative total: I квартал / півріччя / три квартали / рік."""
    periodicity = doc.get("periodicity")
    number = int(doc.get("period_number") or 1)
    if periodicity == "quarter":
        return {1: "H1KV", 2: "HHY", 3: "H3KV", 4: "HY"}.get(number, "HY")
    return {"half_year": "HHY", "nine_months": "H3KV", "year": "HY"}.get(periodicity, "HY")


def type_mark(doc):
    kind = doc.get("report_type") or "original"
    return {"original": "HZ", "new_original": "HZN", "correcting": "HZU"}.get(kind, "HZ")


def year(doc):
    return str(doc.get("year") or (getdate(doc.period_to).year if doc.get("period_to") else ""))


def rows(doc, section=None):
    """{row code: row} of the report (of one section when given)."""
    return {r.row_code: r for r in doc.get("rows") or [] if section is None or (r.section or "") == section}


def value(rows_, code):
    row = rows_.get(code)
    return flt(row.value) if row is not None else 0.0


def m(amount):
    """Money of a cell: «1 234,56», empty when zero, a negative in brackets (as the forms show them)."""
    return money(amount)


def persons(head, values, sep=""):
    """The TINs of the head and of the chief accountant into their boxes (HKBOS1… / HKBOS_1…)."""
    for prefix, key in (("HKBOS", "HKBOS"), ("HKBUH", "HKBUH")):
        digits(prefix, head.get(key) or "", 10, values, sep)
