# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Payment schedule of the customer and supplier documents (T-2779).

Source of truth: docs/взаєморозрахунки/графік-платежів-і-кредитні-лінії.md (А1 dates of the stages, А2 filling by the
payment terms, А3 amounts, А5 movements of «Payment Calendar»). The orders keep their table «Платіжний календар»
(`payment_calendar`) and its own amounts (А4 / А4з); the invoices and the shipment / receipt documents have the table
«Графік платежів» (`payment_schedule`).
"""

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import getdate

CUSTOMER_ORDER = "Customer Order"
SUPPLIER_ORDER = "Supplier Order"
SALES_INVOICE = "Sales Invoice for Payment"
SALES_SHIPMENT = "Sales Shipment"
SUPPLIER_INVOICE = "Supplier Invoice for Payment"
PURCHASE_RECEIPT = "Purchase Receipt"

ORDERS = (CUSTOMER_ORDER, SUPPLIER_ORDER)
SCHEDULE_DOCUMENTS = (SALES_INVOICE, SALES_SHIPMENT, SUPPLIER_INVOICE, PURCHASE_RECEIPT)
DOCUMENTS = ORDERS + SCHEDULE_DOCUMENTS
CUSTOMER_SIDE = (CUSTOMER_ORDER, SALES_INVOICE, SALES_SHIPMENT)
# the order a document refers to: (field, doctype, field of its shipment / receipt date)
ORDER_OF = {
    SALES_INVOICE: ("customer_order", CUSTOMER_ORDER, "shipment_date"),
    SALES_SHIPMENT: ("customer_order", CUSTOMER_ORDER, None),
    SUPPLIER_INVOICE: ("supplier_order", SUPPLIER_ORDER, "receipt_date"),
    PURCHASE_RECEIPT: ("supplier_order", SUPPLIER_ORDER, None),
}
SCHEDULE = "payment_schedule"
CALENDAR = "payment_calendar"
HUNDRED = Decimal(100)
CENT = Decimal("0.01")
REGISTER = "Payment Calendar"


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _round(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _get(doc, field, default=None):
    value = doc.get(field) if hasattr(doc, "get") else getattr(doc, field, None)
    return default if value is None else value


def _set(doc, field, value):
    if isinstance(doc, dict):
        doc[field] = value
    else:
        doc.set(field, value)


def _doctype(doc):
    return _get(doc, "doctype")


def table_of(doc) -> str:
    return CALENDAR if _doctype(doc) in ORDERS else SCHEDULE


def is_customer_side(doc) -> bool:
    return _doctype(doc) in CUSTOMER_SIDE


def applies(doc) -> bool:
    """The schedule is kept for the sale shipments and the receipts from a supplier only."""
    doctype = _doctype(doc)
    if doctype == SALES_SHIPMENT:
        return (_get(doc, "operation_kind") or "sale") == "sale"
    if doctype == PURCHASE_RECEIPT:
        return (_get(doc, "operation_kind") or "from_supplier") == "from_supplier"
    return doctype in DOCUMENTS


# ---------------------------------------------------------------- А1


def base_dates(doc) -> dict:
    """{date_base: date} of the document (А1)."""
    doctype = _doctype(doc)
    posting = getdate(_get(doc, "posting_date") or frappe.utils.today())
    dates = {"document_date": posting, "shipment_date": posting, "order_date": posting}
    if doctype == CUSTOMER_ORDER and _get(doc, "shipment_date"):
        dates["shipment_date"] = getdate(doc.get("shipment_date"))
    elif doctype == SUPPLIER_ORDER and _get(doc, "receipt_date"):
        dates["shipment_date"] = getdate(doc.get("receipt_date"))
    elif doctype in ORDER_OF:
        field, order_doctype, date_field = ORDER_OF[doctype]
        order = _get(doc, field)
        if order:
            fields = ["posting_date"] + ([date_field] if date_field else [])
            values = frappe.db.get_value(order_doctype, order, fields, as_dict=True)
            if values:
                if values.posting_date:
                    dates["order_date"] = getdate(values.posting_date)
                if date_field and values.get(date_field):
                    dates["shipment_date"] = getdate(values.get(date_field))
    return dates


def terms_rows(doc, terms) -> list[dict]:
    """The rows of the schedule by the stages of the terms (А2 step 1)."""
    stages = frappe.get_all(
        "Payment Terms Stage",
        filters={"parent": terms, "parenttype": "Payment Terms"},
        fields=["stage_kind", "payment_percent", "date_base", "offset_days"],
        order_by="idx asc",
    )
    dates = base_dates(doc)
    rows = []
    for stage in stages:
        base = dates.get(stage.date_base or "document_date") or dates["document_date"]
        rows.append(
            {
                "stage_kind": stage.stage_kind,
                "payment_date": base + timedelta(days=int(stage.offset_days or 0)),
                "payment_percent": float(stage.payment_percent or 0),
            }
        )
    return rows


# ---------------------------------------------------------------- А2, А3


def recalc_schedule(doc):
    """А3: the amounts of the rows of «Графік платежів» from the percents; the rounding difference to the last row."""
    rows = list(_get(doc, SCHEDULE) or [])
    if not rows:
        return
    amount = _dec(_get(doc, "document_amount"))
    spent = Decimal(0)
    for row in rows:
        part = _round(amount * _dec(_get(row, "payment_percent")) / HUNDRED)
        _set(row, "payment_amount", float(part))
        spent += part
    if sum((_dec(_get(row, "payment_percent")) for row in rows), Decimal(0)) == HUNDRED:
        last = rows[-1]
        _set(last, "payment_amount", float(_dec(_get(last, "payment_amount")) + amount - spent))


def _recalc_order(doc):
    if _doctype(doc) == CUSTOMER_ORDER:
        from beeone_app.sales.doctype.customer_order.customer_order_calendar_form import recalc_calendar
    else:
        from beeone_app.purchases.pricing import recalc_calendar
    recalc_calendar(doc)


def fill_from_terms(doc):
    """А2: the table of the schedule is rebuilt by `payment_terms`; the orders switch the calendar on."""
    terms = _get(doc, "payment_terms")
    if not terms or not applies(doc):
        return
    rows = terms_rows(doc, terms)
    if not rows:
        return
    table = table_of(doc)
    _set(doc, table, [])
    for row in rows:
        if isinstance(doc, dict):
            doc.setdefault(table, []).append(dict(row))
        else:
            doc.append(table, row)
    if _doctype(doc) in ORDERS:
        _set(doc, "use_payment_calendar", 1)
        _recalc_order(doc)
        return
    recalc_schedule(doc)
    if _doctype(doc) in (SALES_INVOICE, SUPPLIER_INVOICE):
        _set(doc, "due_date", max(getdate(row["payment_date"]) for row in rows))


def terms_of_contract(contract):
    if not contract:
        return None
    terms = frappe.db.get_value("Counterparty Contract", contract, "payment_terms")
    if terms and not frappe.db.get_value("Payment Terms", terms, "deletion_mark"):
        return terms
    return None


def default_terms(doc):
    """The terms of a new document: of its order (when filled), else of the contract."""
    doctype = _doctype(doc)
    if doctype in ORDER_OF:
        field, order_doctype, _date = ORDER_OF[doctype]
        order = _get(doc, field)
        if order:
            terms = frappe.db.get_value(order_doctype, order, "payment_terms")
            if terms:
                return terms
    return terms_of_contract(_get(doc, "contract"))


def on_validate(doc, method=None):
    """Server part of А2/А3 (doc event «validate», after the totals of the document)."""
    if not applies(doc):
        return
    if doc.is_new() and not doc.get("payment_terms"):
        doc.payment_terms = default_terms(doc)
    if doc.doctype in ORDERS:
        if doc.get("payment_terms") and doc.get("use_payment_calendar") and not doc.get(CALENDAR):
            fill_from_terms(doc)
        return
    if doc.get("payment_terms") and not doc.get(SCHEDULE):
        fill_from_terms(doc)
    recalc_schedule(doc)


def check_schedule(doc, method=None):
    """Before posting: the dates are filled and the percents of «Графік платежів» add up to 100."""
    if doc.doctype not in SCHEDULE_DOCUMENTS or not applies(doc):
        return
    rows = doc.get(SCHEDULE) or []
    if not rows:
        return
    for no, row in enumerate(rows, start=1):
        if not row.payment_date:
            frappe.throw(_("Не заповнено дату платежу в рядку {0} графіка платежів").format(no))
    total = sum((_dec(row.payment_percent) for row in rows), Decimal(0))
    if total != HUNDRED:
        frappe.throw(_("Сума відсотків графіка платежів має дорівнювати 100 % (зараз {0} %)").format(_fmt(total)))


def _fmt(value: Decimal) -> str:
    value = value.normalize()
    return format(value.quantize(Decimal(1)) if value == value.to_integral_value() else value, "f")


# ---------------------------------------------------------------- А5


def order_has_plan(doc) -> bool:
    """The order of the document has its own plan of the payments (its calendar is on and has rows)."""
    doctype = _doctype(doc)
    if doctype not in ORDER_OF:
        return False
    field, order_doctype, _date = ORDER_OF[doctype]
    order = _get(doc, field)
    if not order:
        return False
    if not frappe.db.get_value(order_doctype, order, "use_payment_calendar"):
        return False
    row_doctype = "Customer Order Payment Row" if order_doctype == CUSTOMER_ORDER else "Supplier Order Payment Row"
    return bool(frappe.db.exists(row_doctype, {"parent": order, "parenttype": order_doctype}))


def _cash_flow_item(doc):
    from beeone_app.company.settings import get_setting

    field = "cash_flow_item_customer_receipts" if is_customer_side(doc) else "cash_flow_item_supplier_payments"
    try:
        return get_setting(field) or None
    except Exception:
        return None


def calendar_movements(doc, planning_doctype=None, planning_document=None) -> list[dict]:
    """А5: a plan receipt of «Payment Calendar» per row of «Графік платежів» (the document's currency)."""
    if not applies(doc) or doc.doctype not in SCHEDULE_DOCUMENTS:
        return []
    rows = [row for row in doc.get(SCHEDULE) or [] if row.payment_date and _dec(row.payment_amount) > 0]
    if not rows:
        return []
    if doc.doctype != SUPPLIER_INVOICE and order_has_plan(doc):
        return []
    factor = (_dec(doc.get("exchange_rate")) or Decimal(1)) / (_dec(doc.get("exchange_multiplicity")) or Decimal(1))
    direction = "receipt" if is_customer_side(doc) else "payment"
    cash_flow_item = _cash_flow_item(doc)
    result = []
    for row in rows:
        amount = _round(_dec(row.payment_amount))
        result.append(
            {
                "payment_date": getdate(row.payment_date),
                "organization": doc.get("organization"),
                "direction": direction,
                "cash_flow_item": cash_flow_item,
                "counterparty": doc.get("counterparty"),
                "contract": doc.get("contract"),
                "planning_document_type": planning_doctype or doc.doctype,
                "planning_document": planning_document or doc.name,
                "currency": doc.get("currency"),
                "amount_currency": float(amount),
                "amount": float(_round(amount * factor)),
                "movement": "receipt",
            }
        )
    return result


def ensure_movement_registers():
    """«Payment Calendar» is added to the registers of the invoice for payment, the shipment and the receipt (idempotent)."""
    if not frappe.db.exists("DocType", "Document Movements") or not frappe.db.exists("Register", REGISTER):
        return
    from frappe.beeone.registers import meta

    from beeone_app.hooks import ensure_document_movements

    for doctype in (SALES_INVOICE, SALES_SHIPMENT, PURCHASE_RECEIPT):
        current = meta.movement_registers(doctype)
        if not current or REGISTER in current:
            continue
        ensure_document_movements(doctype, current + [REGISTER])
