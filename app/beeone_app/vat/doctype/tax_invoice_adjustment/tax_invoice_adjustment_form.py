# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Tax Invoice Adjustment: «При створенні», «При зміні» of the header and of the rows (PDV-04-2).

Source of truth: docs/пдв/розрахунок-коригування.md (A1 — filling by the invoice, «Кількість після (qty_after), Ціна після
(price_after)» — `delta_base = round(qty_after × price_after, 2) − round(qty_before × price_before, 2)`,
`delta_vat = round(delta_base × rate / 100, 2)`, the totals of the header are the sums of the rows).
"""

import frappe

from beeone_app.core.forms import on_change, on_create, totals
from beeone_app.sales.doctype.customer_order.pricing import _get, _set
from beeone_app.vat.doctype.tax_invoice import tax_invoice as server

DOCTYPE = "Tax Invoice Adjustment"


def _rows(doc):
    return _get(doc, "items", []) or []


def _money(value) -> float:
    return float(server.round2(server.dec(value)))


def _previous_state(tax_invoice, invoice_row):
    """(qty, price) after the last posted adjustment of the row of the invoice, or None when there is none (A1)."""
    found = frappe.db.sql(
        """select i.qty_after, i.price_after from `tabTax Invoice Adjustment Item` i
           join `tabTax Invoice Adjustment` a on a.name = i.parent
           where a.tax_invoice = %s and a.docstatus = 1 and i.invoice_row = %s
           order by a.adjustment_date desc, a.creation desc limit 1""",
        (tax_invoice, invoice_row),
    )
    return found[0] if found else None


def rows_by_invoice(tax_invoice) -> list[dict]:
    """A1: one row per row of the invoice with the figures «before» (the invoice less the posted adjustments) and «after»
    equal to them; the invoice without a quantity (an advance) has the base as the figure."""
    invoice = frappe.get_doc("Tax Invoice", tax_invoice)
    result = []
    for row in invoice.get("items") or []:
        qty, price = row.get("qty"), row.get("price")
        previous = _previous_state(tax_invoice, row.idx)
        if previous:
            qty, price = previous
        if qty is None:
            qty, price = 1, row.get("base")
        result.append(
            {
                "invoice_row": row.idx,
                "item_description": row.get("item_description"),
                "uktzed_code": row.get("uktzed_code"),
                "vat_rate": row.get("vat_rate"),
                "qty_before": qty,
                "price_before": price,
                "qty_after": qty,
                "price_after": price,
                "delta_base": 0,
                "delta_vat": 0,
            }
        )
    return result


def fill_by_invoice(doc):
    """The header (organization, counterparty, contract, currency and rate) and the rows by the invoice of the document."""
    tax_invoice = _get(doc, "tax_invoice")
    if not tax_invoice:
        return
    values = frappe.db.get_value(
        "Tax Invoice", tax_invoice, ["organization", "counterparty", "contract", "currency", "exchange_rate"], as_dict=True
    ) or {}
    for field, value in values.items():
        _set(doc, field, value)
    rows = rows_by_invoice(tax_invoice)
    if hasattr(doc, "set"):
        doc.set("items", [])
        for row in rows:
            doc.append("items", row)
    else:
        doc["items"] = rows
    _recalc(doc)


def calculate_row(row):
    """The change of the base and of the VAT of a row by the figures before and after."""
    before = server.round2(server.dec(_get(row, "qty_before")) * server.dec(_get(row, "price_before")))
    after = server.round2(server.dec(_get(row, "qty_after")) * server.dec(_get(row, "price_after")))
    delta = after - before
    _set(row, "delta_base", float(delta))
    _set(row, "delta_vat", float(server.line_vat(delta, _get(row, "vat_rate"))))


def _recalc(doc):
    rows = _rows(doc)
    for idx, row in enumerate(rows, start=1):
        _set(row, "idx", idx)
        calculate_row(row)
    _set(doc, "delta_base", _money(sum(server.dec(_get(r, "delta_base")) for r in rows)))
    _set(doc, "delta_vat", _money(sum(server.dec(_get(r, "delta_vat")) for r in rows)))


@on_create(DOCTYPE)
def on_create_header(doc):
    _set(doc, "name", None)
    _set(doc, "posting_date", frappe.utils.nowdate())
    _set(doc, "posting_time", frappe.utils.nowtime())
    _set(doc, "adjustment_date", frappe.utils.nowdate())


@on_change(DOCTYPE, "adjustment_date")
def on_change_adjustment_date(doc, row=None):
    """PKU art. 201.10: the deadline follows the date of the calculation (T-3028)."""
    date = _get(doc, "adjustment_date")
    _set(doc, "register_deadline", server.registration_deadline(date) if date else None)


@on_change(DOCTYPE, "tax_invoice")
def on_change_tax_invoice(doc, row=None):
    fill_by_invoice(doc)


@on_change(DOCTYPE, "items.invoice_row")
def on_change_invoice_row(doc, row=None):
    """The row of the invoice fills the description, the UKTZED code, the rate and the figures before."""
    if row is None or not _get(doc, "tax_invoice") or not _get(row, "invoice_row"):
        return
    wanted = next((r for r in rows_by_invoice(_get(doc, "tax_invoice")) if r["invoice_row"] == _get(row, "invoice_row")), None)
    if wanted:
        for field, value in wanted.items():
            _set(row, field, value)
    _recalc(doc)


@on_change(DOCTYPE, "items.qty_after")
def on_change_qty_after(doc, row=None):
    _recalc(doc)


@on_change(DOCTYPE, "items.price_after")
def on_change_price_after(doc, row=None):
    _recalc(doc)


@on_change(DOCTYPE, "items.vat_rate")
def on_change_vat_rate(doc, row=None):
    _recalc(doc)


@on_change(DOCTYPE, "items")
def on_change_items(doc, row=None):
    _recalc(doc)


@totals(DOCTYPE)
def calc_totals(doc):
    """The totals of the header are the sums of the rows; the amounts of the rows are given by the document (checked at posting)."""
    rows = _rows(doc)
    _set(doc, "delta_base", _money(sum(server.dec(_get(r, "delta_base")) for r in rows)))
    _set(doc, "delta_vat", _money(sum(server.dec(_get(r, "delta_vat")) for r in rows)))
