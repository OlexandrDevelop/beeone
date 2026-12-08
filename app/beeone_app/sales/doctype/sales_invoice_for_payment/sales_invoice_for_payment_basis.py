# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Sales Invoice for Payment: fill by the Customer Order (A5), create on the basis (PRD-047).

Source of truth: docs/продажі/рахунок-на-оплату.md (A5, «Введення на підставі»).
A5 takes the header and every row of the order as they are: prices, discounts, VAT and sums are not read again.
From a posted invoice the money documents (the amount is the balance of the register «Invoices for Payment»), the
Sales Shipment (the rows of «Товари») and the Service Act (the rows of «Послуги», T-2760) are created. A row of the
order goes to the table of its item type: «Товари» of the order → «Товари», «Послуги» and works → «Послуги». The records `BASIS` are in
`beeone_app/sales/platform.py`; `Customer Order → Invoice` (PRD-034) calls `fill_from_order`.
"""

import frappe
from frappe.utils import add_days, getdate

from beeone_app.core import forms
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.sales_invoice_for_payment import sales_invoice_for_payment_parties_form as parties
from beeone_app.sales.invoices_balance import balance

INVOICE = "Sales Invoice for Payment"
ORDER = "Customer Order"
SHIPMENT = "Sales Shipment"
ACT = "Service Act"
NOT_POSTED = "Рахунок на оплату не проведено"
CUSTOMER_PAYMENT = "customer_payment"

HEADER = (
    "organization",
    "counterparty",
    "contract",
    "price_type",
    "currency",
    "exchange_rate",
    "exchange_multiplicity",
    "amount_includes_vat",
    "vat_taxation",
    "discount_type",
    "discount_card",
    "bank_account",
)
ROW_FIELDS = (
    "item",
    "item_variant",
    "uom_doctype",
    "uom",
    "conversion_factor",
    "qty",
    "price",
    "discount_percent",
    "discount_amount",
    "amount",
    "vat_rate",
    "vat_amount",
    "total",
    "content",
)
# a row of these item types goes to the act, not to the shipment
SERVICE_TYPES = ("service", "work")


def _due_date(invoice, order):
    dates = [row.payment_date for row in order.get("payment_calendar") or [] if row.get("payment_date")]
    if dates:
        return str(getdate(dates[0]))
    contract = pricing._get(invoice, "contract")
    days = frappe.db.get_value("Counterparty Contract", contract, "payment_term_days") if contract else None
    return str(add_days(getdate(pricing._get(invoice, "posting_date")), days or parties.DEFAULT_PAYMENT_DAYS))


def _bank_account(order):
    account = order.get("bank_account")
    if account and not frappe.db.get_value("Bank Account", account, "is_closed"):
        return account
    return parties._main_bank_account(order.get("organization"))


def fill_from_order(invoice, order):
    """A5: take the header and all rows of `order` as they are; `invoice` is a document or a dict of a form."""
    if isinstance(order, str):
        order = frappe.get_doc(ORDER, order)
    meta = frappe.get_meta(INVOICE)
    for field in HEADER:
        value = order.get(field)
        if value is not None and meta.has_field(field):
            pricing._set(invoice, field, value)
    now = frappe.utils.now_datetime()
    employee = frappe.db.get_value("Employee", {"user": frappe.session.user, "state": ["!=", "dismissed"]}, "name")
    for field, value in (
        ("bank_account", _bank_account(order)),
        ("customer_order", order.name),
        ("name", None),
        ("valid_until", None),
        ("posting_date", now.strftime("%Y-%m-%d")),
        ("posting_time", now.strftime("%H:%M:%S")),
        ("responsible", employee),
    ):
        pricing._set(invoice, field, value)
    pricing._set(invoice, "due_date", _due_date(invoice, order))

    work_order = order.get("operation_kind") == "work_order"
    sources = (order.get("works") or []) if work_order else pricing.sale_rows(order)
    rows = [{f: source.get(f) for f in ROW_FIELDS if source.get(f) is not None} for source in sources]
    fill_rows(invoice, rows)
    return invoice


def fill_rows(invoice, rows):
    """Replace the rows of the invoice by `rows` (dicts): each goes to «Товари» or «Послуги» by its item type (T-2760),
    in the order given; the totals follow. `invoice` is a document or a dict of a form."""
    from beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_items_form import (
        TABLES,
        table_for_item,
    )

    for table in TABLES:
        pricing._set(invoice, table, [])
    for values in rows:
        table = table_for_item(values.get("item"))
        if isinstance(invoice, dict):
            invoice[table].append(values)
        else:
            invoice.append(table, values)
    for table in TABLES:
        pricing.renumber(invoice, table)
    pricing.recalc_totals(invoice, TABLES)


def _posted(source_name):
    invoice = frappe.get_doc(INVOICE, source_name)
    if invoice.docstatus != 1:
        frappe.throw(NOT_POSTED)
    return invoice


def _new_payment(target, source_name, detail_table):
    invoice = _posted(source_name)
    rest = balance(invoice)
    if rest <= 0:
        frappe.throw(f"За рахунком „{invoice.name}“ немає суми до оплати")
    meta = frappe.get_meta(target)
    doc = frappe.new_doc(target)
    for field in ("organization", "counterparty", "currency"):
        doc.set(field, invoice.get(field))
    if meta.has_field("operation_kind"):
        doc.operation_kind = CUSTOMER_PAYMENT
    doc.document_amount = rest
    doc.append(
        detail_table,
        {
            "contract": invoice.get("contract"),
            "invoice_type": INVOICE,
            "invoice": invoice.name,
            "settlement_type": "debt",
            "payment_amount": rest,
            "settlement_amount": rest,
        },
    )
    doc.owner = frappe.session.user
    return doc


@frappe.whitelist()
def make_cash_receipt(source_name):
    return _new_payment("Cash Receipt", source_name, "payment_details")


@frappe.whitelist()
def make_bank_receipt(source_name):
    return _new_payment("Bank Receipt", source_name, "payment_details")


@frappe.whitelist()
def make_card_payment(source_name):
    return _new_payment("Card Payment", source_name, "payment_details")


def _new_from_invoice(target, invoice):
    doc = frappe.new_doc(target)
    meta = frappe.get_meta(target)
    for field in HEADER + ("customer_order",):
        value = invoice.get(field)
        if value is not None and meta.has_field(field):
            doc.set(field, value)
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    doc.owner = frappe.session.user
    doc.responsible = invoice.get("responsible")
    return doc


@frappe.whitelist()
def make_sales_shipment(source_name):
    """Header and the rows of «Товари» of a posted invoice with prices as they are; the warehouse is the user's main one."""
    invoice = _posted(source_name)
    doc = _new_from_invoice(SHIPMENT, invoice)
    doc.operation_kind = "sale"
    doc.warehouse = frappe.db.get_value("User Default", {"user": frappe.session.user}, "warehouse")
    for source in invoice.get(pricing.TABLE) or []:
        if frappe.db.get_value("Item", source.item, "item_type") in SERVICE_TYPES:
            continue
        doc.append("inventory", {f: source.get(f) for f in ROW_FIELDS if source.get(f) is not None})
    pricing.recalc_totals(doc, (pricing.TABLE,))
    return doc


@frappe.whitelist()
def make_service_act(source_name):
    """Header and the rows of «Послуги» of a posted invoice with prices as they are (T-2760); the business line is the
    constant «Основний напрям діяльності»."""
    from beeone_app.company.settings import get_setting

    invoice = _posted(source_name)
    rows = [row for row in invoice.get(pricing.SERVICES) or [] if row.get("item")]
    if not rows:
        frappe.throw(f"У рахунку „{invoice.name}“ немає послуг")
    doc = _new_from_invoice(ACT, invoice)
    if not doc.get("business_line"):
        doc.business_line = get_setting("default_business_line")
    for source in rows:
        values = {f: source.get(f) for f in ROW_FIELDS if source.get(f) is not None}
        if invoice.get("customer_order"):
            values["row_order"] = invoice.customer_order
        doc.append("services", values)
    pricing.recalc_totals(doc, ("services",))
    return doc


def _new_invoice(counterparty):
    doc = frappe.new_doc(INVOICE)
    for handler in forms.registry.get_on_create(INVOICE):
        handler(doc)
    doc.counterparty = counterparty
    doc.contract = parties._main_contract(counterparty, doc.get("organization"))
    return doc


@frappe.whitelist()
def make_invoice_from_event(source_name):
    """Event → Invoice: the counterparty of the event and its main contract «З покупцем»."""
    return _new_invoice(frappe.db.get_value("CRM Event", source_name, "counterparty"))


@frappe.whitelist()
def make_invoice_from_lead(source_name):
    """Converted Lead → Invoice: the counterparty of the lead and its main contract «З покупцем»."""
    return _new_invoice(frappe.db.get_value("Lead", source_name, "counterparty"))
