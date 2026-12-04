# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Shipment: server checks of the calculating columns of the «Запаси» table on save (PRD-063).

Source of truth: docs/продажі/видаткова-накладна.md (section «Поведінка полів › ТЧ «Запаси»»). The arithmetic and the
checks of the amounts are those of the customer order (PRD-026); the balance against the order is checked by PRD-066.
"""

import frappe
from frappe import _

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_order.customer_order_calendar_checks import check_applied_discounts
from beeone_app.sales.doctype.sales_shipment.sales_shipment_header2_form import calc_sales_shipment_totals
from beeone_app.sales.doctype.sales_shipment.sales_shipment_registry import save_check

TOLERANCE = pricing.Decimal("0.01")
COMMISSION_TRANSFER = "commission_transfer"


def _check_uom(row, no):
    """The unit belongs to the item; the factor of an Item UOM is rewritten from the catalogue."""
    if row.uom_doctype != "Item UOM":
        return
    values = frappe.db.get_value("Item UOM", row.uom, ["item", "uom", "conversion_factor"], as_dict=True)
    if not values:
        return
    if values.item != row.item:
        uom_name = frappe.db.get_value("UOM", values.uom, "uom_name") or values.uom
        item_name = frappe.db.get_value("Item", row.item, "item_name") or row.item
        frappe.throw(_("Одиниця „{0}“ не належить номенклатурі „{1}“ (рядок {2})").format(uom_name, item_name, no))
    row.conversion_factor = values.conversion_factor or 1


def _check_row_amounts(doc, row, no):
    if pricing._dec(row.price) < 0:
        frappe.throw(_("Ціна в рядку {0} не може бути від'ємною").format(no))
    if abs(pricing._dec(row.discount_percent)) > 100:
        frappe.throw(_("Знижка має бути від −100 до 100"))
    calculated = pricing._amount_without_discount(row) - pricing._dec(row.discount_amount)
    if abs(pricing._dec(row.amount) - calculated) > TOLERANCE:
        frappe.throw(_("Сума в рядку {0} не відповідає ціні й кількості").format(no))
    row.amount = float(calculated)
    if doc.get("vat_taxation") == "not_taxable":
        if not row.vat_rate or frappe.db.get_value("VAT Rate", row.vat_rate, "vat_kind") != "exempt":
            frappe.throw(_("У рядку {0} для документа без ПДВ допускається лише ставка „Без ПДВ“").format(no))
    pricing._count_vat(doc, row)  # VAT and «Всього» are recounted by the server


def _check_row_order(doc, row, no):
    if not row.row_order:
        return
    if doc.get("operation_kind") == COMMISSION_TRANSFER:
        row.row_order = None
        return
    counterparty = frappe.db.get_value("Customer Order", row.row_order, "counterparty")
    if doc.get("counterparty") and counterparty != doc.counterparty:
        frappe.throw(_("Замовлення „{0}“ не належить контрагенту документа (рядок {1})").format(row.row_order, no))


@save_check
def check_inventory_lines(doc):
    for no, row in enumerate(doc.get(pricing.TABLE) or [], start=1):
        if not row.item:
            continue
        if row.uom:
            _check_uom(row, no)
        _check_row_amounts(doc, row, no)
        _check_row_order(doc, row, no)
    calc_sales_shipment_totals(doc)  # the rows were corrected after @totals


@save_check
def check_auto_discount_detail(doc):
    """«Розшифровка знижок посилається на неіснуючий рядок {n}» and the agreement with the percent of the row."""
    check_applied_discounts(doc)
