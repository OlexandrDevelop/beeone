# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Customer Order: create on the basis — Sales Invoice for Payment, Event, converted Lead (PRD-036).

Source of truth: docs/продажі/замовлення-покупця.md («Введення на підставі», «Поведінка полів › Шапка»).
From an invoice the header and every row (price, discount, VAT) are taken as they are, prices are not read again; from
an event and a converted lead only the counterparty, the contact person and the main contract «З покупцем» are taken.
The number is empty, the date is now, the state is the constant, `responsible` and the author are the current user.
"""

import frappe

from beeone_app.sales.doctype.customer_order import customer_order_parties_form as parties
from beeone_app.sales.doctype.customer_order import customer_order_service_form as service
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_order.customer_order_lines_form import table_for_item

ORDER = "Customer Order"
HEADER = (
    "organization",
    "contract",
    "price_type",
    "currency",
    "exchange_rate",
    "exchange_multiplicity",
    "amount_includes_vat",
    "vat_taxation",
    "bank_account",
    "discount_type",
    "discount_card",
    "use_payment_calendar",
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
    "vat_rate",
    "content",
)


def _new():
    doc = frappe.new_doc(ORDER)
    doc.operation_kind = "sale"
    doc.name = None
    now = frappe.utils.now_datetime()
    doc.posting_date = now.strftime("%Y-%m-%d")
    doc.posting_time = now.strftime("%H:%M:%S")
    doc.order_state = service._setting("new_customer_order_state")
    doc.responsible = service._employee()
    doc.owner = frappe.session.user
    doc.comment = None
    return doc


def _shipment_date(doc, source_date):
    today = str(doc.posting_date)[:10]
    return source_date if source_date and str(source_date)[:10] >= today else today


def _finish(doc):
    """Totals are recounted from the rows; the detail of automatic discounts is cleared (recounted on save)."""
    doc.set("auto_discount_detail", [])
    for row in pricing.sale_rows(doc):
        pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc)
    return doc


def _fill_counterparty(doc, counterparty, contact_person):
    doc.counterparty = counterparty
    doc.contact_person = contact_person
    if not doc.organization:
        doc.organization = parties._user_organization()
    # the main contract of the counterparty (as on choosing it); empty when there is none — the check on save asks for it
    doc.contract = parties._main_contract(counterparty, doc.organization)
    if doc.contract:
        parties._apply_contract(doc)
    if not doc.bank_account:
        doc.bank_account = parties._main_bank_account(doc.organization)
    parties._set_taxation(doc)
    doc.shipment_date = _shipment_date(doc, None)


@frappe.whitelist()
def make_customer_order_from_invoice(source_name):
    invoice = frappe.get_doc("Sales Invoice for Payment", source_name)
    doc = _new()
    doc.counterparty = invoice.get("counterparty")
    doc.contact_person = invoice.get("contact_person")
    for field in HEADER:
        value = invoice.get(field)
        if value is not None and frappe.get_meta(ORDER).has_field(field):
            doc.set(field, value)
    doc.shipment_date = _shipment_date(doc, invoice.get("shipment_date"))
    for source in pricing.sale_rows(invoice):  # «Товари», then «Послуги» of the invoice (T-2760)
        row = {field: source.get(field) for field in ROW_FIELDS if source.get(field) is not None}
        row["reserve"] = 0
        # the goods go to «Товари», the services to «Послуги» (T-2755)
        doc.append(table_for_item(row.get("item")), row)
    return _finish(doc)


@frappe.whitelist()
def make_customer_order_from_event(source_name):
    event = frappe.get_doc("CRM Event", source_name)
    doc = _new()
    _fill_counterparty(doc, event.get("counterparty"), event.get("contact_person"))
    return _finish(doc)


def _lead_contact(counterparty):
    """The main contact person of the counterparty created from the lead."""
    found = frappe.get_all(
        "Contact Person",
        filters={"counterparty": counterparty, "deletion_mark": 0},
        pluck="name",
        order_by="is_main desc, creation asc",
        limit=1,
    )
    return found[0] if found else None


@frappe.whitelist()
def make_customer_order_from_lead(source_name):
    lead = frappe.get_doc("Lead", source_name)
    if not lead.get("counterparty"):
        frappe.throw("Введення на підставі ліда доступне лише після його перетворення на контрагента")
    doc = _new()
    _fill_counterparty(doc, lead.counterparty, _lead_contact(lead.counterparty))
    return _finish(doc)
