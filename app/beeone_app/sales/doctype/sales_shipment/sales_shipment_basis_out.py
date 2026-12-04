# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Shipment as a basis: Customer Return, Commission Agent Report, Asset Disposal (PRD-072).

Source of truth: docs/продажі/видаткова-накладна.md («Введення на підставі»). Only a posted shipment is a basis; the
created documents are neither posted nor numbered. The rows of the return take the shipped quantity minus the already
returned one (`customer_return_fill.fill_from_shipment`, the same rule as the command «Заповнити за накладною»); the
report takes the transferred positions minus those already shown in posted reports. The pairs of this module are
registered in `beeone_app/sales/platform.py` (`BASIS`).
"""

from decimal import Decimal

import frappe

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_return import customer_return_fill as return_fill

SHIPMENT = "Sales Shipment"
RETURN = "Customer Return"
REPORT = "Commission Agent Report"
DISPOSAL = "Asset Disposal"
REPORT_ROWS = "Commission Agent Report Item"
EPSILON = Decimal("0.0000001")
RETURN_HEADER = (
    "organization",
    "counterparty",
    "contract",
    "warehouse",
    "department",
    "currency",
    "exchange_rate",
    "exchange_multiplicity",
    "amount_includes_vat",
    "vat_taxation",
    "business_line",
)
REPORT_HEADER = (
    "organization",
    "counterparty",
    "contract",
    "department",
    "currency",
    "exchange_rate",
    "exchange_multiplicity",
    "amount_includes_vat",
    "vat_taxation",
    "business_line",
)
ROW_KEY = ("item", "item_variant", "batch")


def _shipment(source_name):
    shipment = frappe.get_doc(SHIPMENT, source_name)
    if shipment.docstatus != 1:
        frappe.throw("Видаткову накладну не проведено")
    return shipment


def _new(target, shipment, fields):
    doc = frappe.new_doc(target)
    meta = frappe.get_meta(target)
    for field in fields:
        if meta.has_field(field) and shipment.get(field) is not None:
            doc.set(field, shipment.get(field))
    return doc


@frappe.whitelist()
def make_customer_return(source_name):
    shipment = _shipment(source_name)
    if shipment.get("operation_kind") != "sale":
        frappe.throw("Повернення доступне лише для виду операції „Продаж“")
    doc = _new(RETURN, shipment, RETURN_HEADER)
    doc.operation_kind = "from_customer"
    doc.base_shipment = shipment.name
    doc.restore_order_balance = 1 if shipment.get("customer_order") else 0
    # rows, prices, batches, serial numbers; throws «За накладною „…“ усе вже повернено» without a remainder
    return_fill.fill_from_shipment(doc)
    return doc


def reported_base_qty(shipment) -> dict:
    """{(item, variant, batch): Σ qty × conversion_factor} of the posted reports of the counterparty and contract."""
    conditions = ["r.docstatus = 1", "r.organization = %(organization)s", "r.counterparty = %(counterparty)s"]
    values = {"organization": shipment.get("organization"), "counterparty": shipment.get("counterparty")}
    if shipment.get("contract"):
        conditions.append("r.contract = %(contract)s")
        values["contract"] = shipment.contract
    found = frappe.db.sql(
        f"select i.item, i.item_variant, i.batch, "
        f"coalesce(sum(i.qty * coalesce(nullif(i.conversion_factor, 0), 1)), 0) "
        f"from `tab{REPORT_ROWS}` i join `tab{REPORT}` r on r.name = i.parent "
        f"where {' and '.join(conditions)} group by i.item, i.item_variant, i.batch",
        values,
    )
    return {(item, variant or None, batch or None): pricing._dec(qty) for item, variant, batch, qty in found}


@frappe.whitelist()
def make_commission_report(source_name):
    shipment = _shipment(source_name)
    if shipment.get("operation_kind") != "commission_transfer":
        frappe.throw("Звіт комісіонера доступний лише для виду операції „Передача на комісію“")
    doc = _new(REPORT, shipment, REPORT_HEADER)
    left = reported_base_qty(shipment)
    # the period is the previous month, the percent comes from the contract (docs/продажі/звіт-комісіонера.md:140, 175)
    from beeone_app.sales.doctype.commission_agent_report import commission_agent_report_form as report_form

    doc.period_from, doc.period_to = report_form.previous_month()
    percent = report_form.contract_percent(shipment.get("contract")) or 0
    doc.commission_percent = percent
    for source in shipment.get("inventory") or []:
        if not source.get("item"):
            continue
        factor = pricing._dec(source.get("conversion_factor") or 1) or Decimal(1)
        qty = pricing._dec(source.get("qty")) * factor
        key = tuple(source.get(field) or None for field in ROW_KEY)
        taken = min(qty, left.get(key, Decimal(0)))
        left[key] = left.get(key, Decimal(0)) - taken
        remainder = qty - taken
        if remainder <= EPSILON:
            continue
        row_qty = remainder / factor
        # А11: the price of the report is the transfer price (the price of the shipment row), not the total with VAT
        price = pricing._dec(source.get("price"))
        doc.append(
            "inventory",
            {
                "item": source.item,
                "item_variant": source.get("item_variant"),
                "batch": source.get("batch"),
                "uom_doctype": source.get("uom_doctype"),
                "uom": source.get("uom"),
                "conversion_factor": float(factor),
                "vat_rate": source.get("vat_rate"),
                "qty": float(row_qty),
                "price": float(pricing._round2(price)),
                "row_commission_percent": percent,
            },
        )
    if not doc.get("inventory"):
        frappe.throw(f"За накладною „{shipment.name}“ усі передані запаси вже відображені у звітах")
    report_form.recalculate(doc)
    return doc


@frappe.whitelist()
def make_asset_disposal(source_name):
    shipment = _shipment(source_name)
    assets = [row for row in shipment.get("assets") or [] if row.get("asset")]
    if shipment.get("operation_kind") != "sale" or not assets:
        frappe.throw("У накладній немає майна для списання")
    doc = _new(DISPOSAL, shipment, ("organization", "counterparty", "business_line"))
    doc.operation_kind = "sale"
    doc.sale_document = shipment.name
    for row in assets:
        doc.append("assets", {"asset": row.asset})
    return doc
