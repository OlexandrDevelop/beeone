# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Tax Invoice: «При створенні», «При копіюванні», «При зміні» of the header — number, dates, base document (PDV-010).

Source of truth: docs/пдв/податкова-накладна.md (sections «Нумерація і дата», «Поведінка полів › Шапка», A1, A2, A5).
The server rules (number, dates, rate) are in `tax_invoice.py`; the calculation of rows, VAT and totals (A3, A4, A4а) is PDV-011 and is at the end of this file.
"""

import frappe

from beeone_app.core.forms import on_change, on_copy, on_create, totals
from beeone_app.sales.doctype.customer_order.pricing import _get, _set
from beeone_app.vat.doctype.tax_invoice import tax_invoice as server

DOCTYPE = "Tax Invoice"
FIRST_EVENT = {
    "Sales Shipment": "goods_shipment",
    "Service Act": "service_document",
    "Bank Receipt": "payment",
    "Cash Receipt": "payment",
}
RESET_FIELDS = ("invoice_number", "erpn_reg_number", "erpn_reg_date", "register_deadline", "signed_document")


def _date(doc):
    return str(_get(doc, "invoice_date") or frappe.utils.today())[:10]


def _read_rate(doc):
    from beeone_app.company import currency_rates

    currency = _get(doc, "currency")
    if not currency or currency == server.accounting_currency():
        _set(doc, "exchange_rate", 1)
        return
    found = currency_rates.get_rate(currency, _date(doc))
    if not found:
        frappe.msgprint(
            frappe._("Не задано курс {0} на {1}").format(currency, _date(doc)), indicator="red"
        )
        _set(doc, "exchange_rate", None)
        return
    _set(doc, "exchange_rate", float(found["rate"]) / (int(found["multiplicity"]) or 1))


def _read_deadline(doc):
    days = server.register_days(_get(doc, "organization"), _date(doc))
    _set(
        doc,
        "register_deadline",
        frappe.utils.add_days(_date(doc), days) if days is not None else None,
    )


def _fill_by_base(doc):
    """A1/A5 and the header fields taken from the base document; the document-dependent fields are read-only."""
    document_type, document = _get(doc, "base_document_type"), _get(doc, "base_document")
    if not (document_type and document):
        return
    source = frappe.db.get_value(
        document_type, document, ["organization", "counterparty", "currency"]
        + (["contract"] if frappe.get_meta(document_type).has_field("contract") else []),
        as_dict=True,
    ) or {}
    if not source.get("contract") and FIRST_EVENT.get(document_type) == "payment":
        # a payment has no contract in the header: it is in the rows of the payment decoding (the first row)
        source["contract"] = (
            frappe.db.get_value(
                f"{document_type} Payment Detail", {"parent": document, "parenttype": document_type}, "contract", order_by="idx"
            )
            or None
        )
    _set(doc, "first_event_kind", FIRST_EVENT.get(document_type))
    _set(doc, "operation_kind", "prepayment" if FIRST_EVENT.get(document_type) == "payment" else "shipment")
    for field in ("organization", "counterparty", "currency", "contract"):
        if source.get(field):
            _set(doc, field, source[field])
    counterparty = _get(doc, "counterparty")
    if counterparty:
        tin, name, branch = frappe.db.get_value(
            "Counterparty", counterparty, ["itn", "full_name", "branch_code"]
        ) or (None, None, None)
        if tin:
            _set(doc, "buyer_tin", tin)
            _set(doc, "buyer_name", name or frappe.db.get_value("Counterparty", counterparty, "counterparty_name"))
            _set(doc, "buyer_branch", branch)
        else:
            # T-2564: a buyer without an ITN is not a VAT payer — the invoice is not given to the buyer (reason 02),
            # the buyer is «Неплатник» with the ITN 100000000000 (податкова-накладна.md, А9 / ЄРПН)
            from beeone_app.vat.integrations.erpn_body import NON_PAYER_NAME, NON_PAYER_TIN

            _set(doc, "no_invoice_reason", "buyer_not_payer")
            _set(doc, "buyer_tin", NON_PAYER_TIN)
            _set(doc, "buyer_name", NON_PAYER_NAME)
            _set(doc, "buyer_branch", None)
    event_date = server.base_event_date(document_type, document)
    if event_date:
        _set(doc, "invoice_date", str(event_date)[:10])
        _set(doc, "posting_date", str(event_date)[:10])
    _read_rate(doc)
    _read_deadline(doc)
    rows = server.rows_by_base(
        _get(doc, "organization"),
        document_type,
        document,
        _get(doc, "operation_kind"),
        _get(doc, "counterparty"),
        _get(doc, "contract"),
    )
    _replace_items(doc, rows)


fill_by_base = _fill_by_base  # the same rules for «Створити на підставі» (the server fills the new document)


def _replace_items(doc, rows):
    if hasattr(doc, "set"):
        doc.set("items", [])
        for row in rows:
            doc.append("items", row)
    else:
        doc["items"] = rows
    _renumber(doc)
    _recalc(doc)


@on_create(DOCTYPE)
def on_create_header(doc):
    _set(doc, "name", None)
    _set(doc, "posting_date", frappe.utils.nowdate())
    _set(doc, "posting_time", frappe.utils.nowtime())
    _set(doc, "invoice_date", frappe.utils.nowdate())
    _set(doc, "invoice_number", None)
    _set(doc, "currency", server.accounting_currency())
    _set(doc, "exchange_rate", 1)
    _read_deadline(doc)


@on_copy(DOCTYPE)
def on_copy_header(doc, source):
    for field in RESET_FIELDS:
        _set(doc, field, None)
    _set(doc, "name", None)
    _set(doc, "erpn_status", "not_registered")
    _set(doc, "posting_date", frappe.utils.nowdate())
    _set(doc, "posting_time", frappe.utils.nowtime())
    _set(doc, "invoice_date", frappe.utils.nowdate())
    _read_rate(doc)
    _read_deadline(doc)


@on_change(DOCTYPE, "base_document")
def on_change_base_document(doc, row=None):
    _fill_by_base(doc)


@on_change(DOCTYPE, "invoice_date")
def on_change_invoice_date(doc, row=None):
    _read_deadline(doc)
    _read_rate(doc)


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    _read_rate(doc)


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    _read_deadline(doc)


# ---------------------------------------------------------------------- PDV-011: rows and totals


def _rows(doc):
    return _get(doc, "items", []) or []


def _renumber(doc):
    for idx, row in enumerate(_rows(doc), start=1):
        _set(row, "idx", idx)


def _recalc(doc):
    """A3 for every row and the totals as the sum of the rounded rows (after a change, adding, deleting, copying)."""
    for row in _rows(doc):
        server.calculate_row(row, _get(doc, "operation_kind"))
    server.set_totals(doc)


def _calc_row(doc, row):
    if row is not None:
        server.calculate_row(row, _get(doc, "operation_kind"))
    server.set_totals(doc)


@totals(DOCTYPE)
def calc_tax_invoice_totals(doc):
    _renumber(doc)
    _recalc(doc)


@on_copy(DOCTYPE)
def on_copy_rows(doc, source):
    # no stale aggregate from the original: renumber and recalculate from the copied rows
    _renumber(doc)
    _recalc(doc)


@on_change(DOCTYPE, "items.item")
def on_change_item(doc, row=None):
    """The item fills the description, the UKTZED/DKPP code, the unit and the VAT rate; qty and price stay."""
    if row is None:
        return
    for field, value in server.item_fill(_get(row, "item")).items():
        if field == "exemption_code" or value is not None:
            _set(row, field, value)
    _calc_row(doc, row)


@on_change(DOCTYPE, "items.qty")
def on_change_qty(doc, row=None):
    _calc_row(doc, row)


@on_change(DOCTYPE, "items.price")
def on_change_price(doc, row=None):
    _calc_row(doc, row)


@on_change(DOCTYPE, "items.vat_rate")
def on_change_vat_rate(doc, row=None):
    """The VAT follows the rate: 0 for «Без ПДВ», «Не об'єкт» and the zero rate; the exemption code is kept only for «Без ПДВ»."""
    if row is not None and _get(doc, "operation_kind") == "prepayment" and _get(row, "total"):
        # the amount with VAT is the entered one: the VAT is taken from inside it
        _set(row, "base", 0)
    _calc_row(doc, row)


@on_change(DOCTYPE, "items.base")
def on_change_base(doc, row=None):
    _calc_row(doc, row)


@on_change(DOCTYPE, "items.total")
def on_change_total(doc, row=None):
    """An advance: the amount with VAT is given, `vat = total × rate/(100+rate)`, `base = total − vat`."""
    if row is not None and _get(doc, "operation_kind") == "prepayment":
        _set(row, "base", 0)
    _calc_row(doc, row)


@on_change(DOCTYPE, "items")
def on_change_items(doc, row=None):
    """Adding or deleting a row: renumber and recalculate."""
    _renumber(doc)
    _recalc(doc)


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    _recalc(doc)


@on_change(DOCTYPE, "bases.document")
def on_change_basis_document(doc, row=None):
    """«Основи › При зміні»: the date and the amounts come from the document, the rows are regrouped by rate (A4)."""
    if row is not None and _get(row, "document_type") and _get(row, "document"):
        values = frappe.db.get_value(
            _get(row, "document_type"), _get(row, "document"), ["posting_date", "document_amount", "vat_amount"], as_dict=True
        ) or {}
        _set(row, "document_date", values.get("posting_date"))
        _set(row, "document_amount", values.get("document_amount"))
        _set(row, "document_vat", values.get("vat_amount"))
    _regroup_summary(doc)


@on_change(DOCTYPE, "bases")
def on_change_bases(doc, row=None):
    _regroup_summary(doc)


def _regroup_summary(doc):
    if _get(doc, "operation_kind") != "summary_month":
        return
    if _get(doc, "no_invoice_reason") in server.SELF_REASONS:
        return  # the rows of an invoice «на себе» come from the entries of the documents (tax_invoice_self), not from the sale rows
    bases = [
        {"document_type": _get(b, "document_type"), "document": _get(b, "document")}
        for b in _get(doc, "bases", []) or []
    ]
    rows = server.rows_by_bases(bases)
    description = frappe._("Роздрібні продажі за {0}").format(str(_get(doc, "invoice_date") or "")[:7])
    for row in rows:
        row["item_description"] = description
        row["qty"] = None
        row["price"] = None
    _replace_items(doc, rows)
