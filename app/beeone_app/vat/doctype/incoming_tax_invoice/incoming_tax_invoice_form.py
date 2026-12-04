# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Incoming Tax Invoice: totals of the document (PDV-05-2).

Source of truth: docs/пдв/вхідна-податкова-накладна.md («Підсумки документа»): `total_base` = Σ `base`,
`total_vat` = Σ `vat_amount`, `total_amount` = `total_base + total_vat`; recalculated at a change of the rows.
"""

from beeone_app.core.forms import on_change, totals
from beeone_app.sales.doctype.customer_order.pricing import _get, _set

DOCTYPE = "Incoming Tax Invoice"


def _sum(doc, field):
    return round(sum(float(_get(row, field) or 0) for row in _get(doc, "items", []) or []), 2)


@totals(DOCTYPE)
def calc_totals(doc):
    base, vat = _sum(doc, "base"), _sum(doc, "vat_amount")
    _set(doc, "total_base", base)
    _set(doc, "total_vat", vat)
    _set(doc, "total_amount", round(base + vat, 2))


@on_change(DOCTYPE, "items.base")
def on_change_base(doc, row=None):
    calc_totals(doc)


@on_change(DOCTYPE, "items.vat_amount")
def on_change_vat_amount(doc, row=None):
    calc_totals(doc)


@on_change(DOCTYPE, "items")
def on_change_items(doc, row=None):
    calc_totals(doc)
