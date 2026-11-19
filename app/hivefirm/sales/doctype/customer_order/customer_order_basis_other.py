# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Order: create on the basis — documents of other subsystems (PRD-035).

Source of truth: docs/продажі/замовлення-покупця.md (sections «Введення на підставі», «Замовлення-наряд»).
Money (Cash Receipt, Bank Receipt, Card Payment), Supplier Order, Production Order, Tax Invoice on an advance, CRM Event,
Time Sheet Entry and Piecework Order. For a canceled order only the Event is available.
"""

from decimal import Decimal

import frappe
from frappe.utils import flt

from hivefirm.sales.doctype.customer_order import customer_order_list as order_list
from hivefirm.sales.doctype.customer_order import customer_order_orders_movements as movements
from hivefirm.sales.doctype.customer_order import pricing

ORDER = "Customer Order"
PAYMENTS = ("Cash Receipt", "Bank Receipt", "Card Payment")
CLOSED_GROUPS = ("completed", "canceled")
GROUP_TITLES = {"completed": "Завершене", "canceled": "Скасоване"}


def _order(source_name, allow_canceled=False):
    order = frappe.get_doc(ORDER, source_name)
    if not allow_canceled and movements.state_group(order) == "canceled":
        frappe.throw("Замовлення у стані „Скасоване“: введення на підставі недоступне")
    return order


def _state_title(order):
    return GROUP_TITLES[movements.state_group(order)]


def _employee():
    return frappe.db.get_value("Employee", {"user": frappe.session.user, "deletion_mark": 0}, "name")


def _new(target, order, fields):
    doc = frappe.new_doc(target)
    meta = frappe.get_meta(target)
    for field in fields:
        if order.get(field) is not None and meta.has_field(field):
            doc.set(field, order.get(field))
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    return doc


def _uom(row):
    return {field: row.get(field) for field in ("uom_doctype", "uom", "conversion_factor") if row.get(field) is not None}


def _factor(row):
    return pricing._dec(row.get("conversion_factor") or 1) or Decimal(1)


# ---------------------------------------------------------------- payments


def unpaid_amount(order):
    """Document amount less the customer payments by the order in the register «Розрахунки з покупцями», not below 0."""
    paid = order_list.paid_amounts([order.name]).get(order.name) or 0
    return max(flt(order.document_amount) - flt(paid), 0)


def _payment(target, order, extra=()):
    amount = unpaid_amount(order)
    doc = _new(target, order, ("organization", "counterparty", "currency", "exchange_rate", "exchange_multiplicity") + tuple(extra))
    if frappe.get_meta(target).get_field("operation_kind").options.find("customer_payment") >= 0:
        doc.operation_kind = "customer_payment"
    doc.document_amount = amount
    doc.append(
        "payment_details",
        {
            "contract": order.contract,
            "order_type": ORDER,
            "order": order.name,
            "settlement_type": "advance",
            "settlement_rate": order.get("exchange_rate"),
            "settlement_multiplicity": order.get("exchange_multiplicity"),
            "settlement_amount": amount,
            "payment_amount": amount,
        },
    )
    if amount <= 0:
        frappe.msgprint(f"Замовлення „{order.name}“ повністю оплачене")
    return doc


@frappe.whitelist()
def make_cash_receipt(source_name):
    return _payment("Cash Receipt", _order(source_name))


@frappe.whitelist()
def make_bank_receipt(source_name):
    return _payment("Bank Receipt", _order(source_name), ("bank_account",))


@frappe.whitelist()
def make_card_payment(source_name):
    return _payment("Card Payment", _order(source_name))


# ---------------------------------------------------------------- Supplier Order


@frappe.whitelist()
def make_supplier_order(source_name):
    from hivefirm.inventory import stock_queries

    order = _order(source_name)
    warehouse = order.get("reserve_warehouse")
    doc = _new("Supplier Order", order, ("organization", "currency", "exchange_rate", "exchange_multiplicity", "department"))
    doc.customer_order = order.name
    doc.receipt_warehouse = warehouse
    doc.responsible = _employee()
    free = {}
    for row in order.get("inventory") or []:
        if not row.get("item") or frappe.db.get_value("Item", row.item, "item_type") != "stock":
            continue
        key = (row.item, row.get("item_variant") or "")
        if key not in free:
            free[key] = Decimal(str(stock_queries.free_balance(order.organization, warehouse, row.item, row.get("item_variant") or "")[0]))
        need = movements._base_qty(row)
        short = max(need - max(free[key], Decimal(0)), Decimal(0))
        free[key] -= need
        if short <= 0:
            continue
        doc.append(
            "inventory",
            {
                "item": row.item,
                "item_variant": row.get("item_variant"),
                **_uom(row),
                "qty": float(short / _factor(row)),
                "row_customer_order": order.name,
            },
        )
    if not doc.get("inventory"):
        frappe.throw(f"За замовленням „{order.name}“ немає нестачі запасів")
    return doc


# ---------------------------------------------------------------- Production Order (П5)


def _specification(item, variant):
    filters = {"item": item, "state": "active", "deletion_mark": 0}
    if variant:
        filters["item_variant"] = variant
    return frappe.db.get_value("Bill of Materials", filters, "name", order_by="creation desc")


@frappe.whitelist()
def make_production_order(source_name):
    order = _order(source_name)
    doc = _new("Production Order", order, ("organization", "department"))
    doc.customer_order = order.name
    doc.responsible = _employee()
    for row in order.get("inventory") or []:
        if not row.get("item") or frappe.db.get_value("Item", row.item, "item_type") != "stock":
            continue
        bom = _specification(row.item, row.get("item_variant"))
        if not bom:
            continue
        doc.append(
            "products",
            {"item": row.item, "item_variant": row.get("item_variant"), "bom": bom, "qty": row.qty, **_uom(row)},
        )
    if not doc.get("products"):
        frappe.throw(f"У замовленні „{order.name}“ немає продукції зі специфікацією")
    return doc


# ---------------------------------------------------------------- Tax Invoice on an advance (П2)


@frappe.whitelist()
def make_tax_invoice(source_name):
    from hivefirm.vat.doctype.tax_invoice import tax_invoice as vat

    order = _order(source_name)
    payments = []
    for doctype in ("Cash Receipt", "Bank Receipt"):
        for name in frappe.get_all(
            doctype + " Payment Detail",
            filters={"order_type": ORDER, "order": order.name, "settlement_type": "advance", "parenttype": doctype},
            pluck="parent",
            order_by="creation asc",
        ):
            if name not in [p[1] for p in payments] and frappe.db.get_value(doctype, name, "docstatus") == 1:
                payments.append((doctype, name))
    rows = []
    for doctype, name in payments:
        rows += vat.rows_by_base(order.organization, doctype, name, "prepayment")
    if not payments or not rows:
        frappe.throw("Оплат за замовленням немає")
    first = payments[0]
    doc = _new("Tax Invoice", order, ("organization", "counterparty", "contract", "currency"))
    doc.operation_kind = "prepayment"
    doc.first_event_kind = "payment"
    doc.base_document_type, doc.base_document = first
    tin, name, branch = frappe.db.get_value("Counterparty", order.counterparty, ["itn", "full_name", "branch_code"]) or (None,) * 3
    doc.buyer_tin = tin
    doc.buyer_name = name or frappe.db.get_value("Counterparty", order.counterparty, "counterparty_name")
    doc.buyer_branch = branch
    for row in rows:
        doc.append("items", row)
    for doctype, payment in payments:
        doc.append("bases", {"document_type": doctype, "document": payment})
    doc.total_base = sum(flt(row["base"]) for row in rows)
    doc.total_vat = sum(flt(row["vat_amount"]) for row in rows)
    doc.total_amount = sum(flt(row["total"]) for row in rows)
    return doc


# ---------------------------------------------------------------- Event


@frappe.whitelist()
def make_event(source_name):
    order = _order(source_name, allow_canceled=True)
    doc = frappe.new_doc("CRM Event")
    doc.counterparty = order.counterparty
    doc.contact_person = order.get("contact_person")
    doc.subject = order.name
    doc.related_doctype = ORDER
    doc.related_document = order.name
    doc.responsible = _employee()
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    return doc


# ---------------------------------------------------------------- Time Sheet Entry


@frappe.whitelist()
def make_time_sheet_entry(source_name):
    order = _order(source_name)
    if movements.state_group(order) in CLOSED_GROUPS:
        frappe.throw(f"Введення на підставі недоступне в стані „{_state_title(order)}“")
    doc = _new("Time Sheet Entry", order, ("organization", "department"))
    doc.responsible = frappe.session.user
    performers = (order.get("performers") or []) if order.operation_kind == "work_order" else []
    if not performers:
        doc.employee = _employee()
        doc.append("entries", {"work_date": doc.posting_date, "customer_order": order.name})
        return doc
    doc.employee = performers[0].employee
    for row in performers:
        interval = " – ".join(str(v) for v in (row.get("line_start"), row.get("line_end")) if v)
        parts = [part for part in (row.get("enterprise_resource"), interval) if part]
        if row.employee and row.employee != doc.employee:
            parts.insert(0, row.employee)
        doc.append(
            "entries",
            {
                "work_date": str(row.get("line_start") or doc.posting_date)[:10],
                "customer_order": order.name,
                "hours": row.get("hours"),
                "description": "; ".join(parts) or None,
            },
        )
    doc.total_hours = sum(flt(row.get("hours")) for row in performers)
    return doc


# ---------------------------------------------------------------- Piecework Order


@frappe.whitelist()
def make_piecework_order(source_name):
    order = _order(source_name)
    if order.operation_kind != "work_order":
        frappe.throw("Відрядний наряд вводиться лише на підставі замовлення-наряду")
    doc = _new("Piecework Order", order, ("organization", "department"))
    doc.order = order.name
    doc.state = "done"
    doc.responsible = _employee()
    employees = [row.employee for row in order.get("performers") or [] if row.get("employee")]
    employees = employees or [order.get("default_performer")]
    for work in order.get("works") or []:
        if not work.get("item"):
            continue
        # the quantity of a work is shared evenly between the performers; the piece rate is set in the document
        qty = float(pricing._dec(work.qty) / len(employees))
        for employee in employees:
            doc.append(
                "works",
                {"employee": employee, "item": work.item, "qty": qty, "uom": work.get("uom") if work.get("uom_doctype") == "UOM" else None, "conversion_factor": work.get("conversion_factor")},
            )
    if not doc.get("works"):
        frappe.throw(f"У замовленні „{order.name}“ немає робіт")
    return doc
