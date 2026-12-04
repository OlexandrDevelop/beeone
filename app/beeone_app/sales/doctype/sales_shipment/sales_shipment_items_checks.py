# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Shipment: save checks of the identity columns of the «Запаси» table — item, variant, batch, stock owner,
consignor contract, bin (PRD-062).

Source of truth: docs/продажі/видаткова-накладна.md (section «Поведінка полів › ТЧ «Запаси»»).
The balances at posting are checked by PRD-066.
"""

import frappe
from frappe import _
from frappe.utils import getdate, nowdate

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.sales_shipment.sales_shipment_items_form import (
    CONSIGNED,
    OWN,
    SALE,
    STOCK_ITEM_TYPES,
    _setting,
)
from beeone_app.sales.doctype.sales_shipment.sales_shipment_registry import save_check

COMMISSION_TRANSFER = "commission_transfer"


def _item_name(item):
    return frappe.db.get_value("Item", item, "item_name") or item


def _check_item(row, no):
    item = frappe.db.get_value("Item", row.item, ["item_name", "is_group", "item_type", "disabled"], as_dict=True)
    if not item:
        return
    if item.is_group:
        frappe.throw(_("Не можна вибрати групу „{0}“ (рядок {1})").format(item.item_name, no))
    if item.disabled:
        frappe.throw(_("Номенклатуру „{0}“ (рядок {1}) позначено на видалення").format(item.item_name, no))
    if item.item_type not in STOCK_ITEM_TYPES:
        frappe.throw(_("Номенклатура „{0}“ (рядок {1}) не є запасом").format(item.item_name, no))


def _check_variant(row, no):
    from beeone_app.sales.doctype.customer_order.customer_order_lines_form import _variant_fits_item

    if not _variant_fits_item(row.item_variant, row.item):
        frappe.throw(_("Характеристика не належить номенклатурі"))
    if frappe.db.get_value("Item Variant", row.item_variant, "disabled"):
        frappe.throw(_("Характеристику (рядок {0}) позначено на видалення").format(no))


def _check_batch(doc, row, no):
    batch_item, batch_no, disabled = frappe.db.get_value("Item Batch", row.batch, ["item", "batch_no", "disabled"])
    if batch_item != row.item:
        frappe.throw(_("Партія „{0}“ не належить номенклатурі „{1}“ (рядок {2})").format(batch_no, _item_name(row.item), no))
    if disabled:
        frappe.throw(_("Партію „{0}“ (рядок {1}) позначено на видалення").format(batch_no, no))
    # docs/номенклатура/партії.md (Термін придатності): the constant «Забороняти продаж прострочених партій» forbids a sale
    expiry = frappe.db.get_value("Item Batch", row.batch, "expiry_date")
    if (
        expiry
        and (doc.get("operation_kind") or SALE) == SALE
        and _setting("block_expired_batch_sale")
        and getdate(expiry) < getdate(doc.get("posting_date") or nowdate())
    ):
        frappe.throw(_("Термін придатності партії вичерпано: „{0}“ (рядок {1})").format(batch_no, no))


def _check_owner(doc, row, no):
    owner = row.stock_owner or OWN
    if owner == CONSIGNED:
        if (doc.get("operation_kind") or SALE) == COMMISSION_TRANSFER:
            frappe.throw(_("Передавати на комісію прийняті на комісію запаси неможливо"))
        if not _setting("use_commission_in") or doc.get("operation_kind") != SALE:
            frappe.throw(_("Запаси, прийняті на комісію, недоступні (рядок {0})").format(no))
    if row.consignor_contract:
        contract_kind, organization, title = frappe.db.get_value(
            "Counterparty Contract", row.consignor_contract, ["contract_kind", "organization", "contract_name"]
        ) or (None, None, None)
        label = title or row.consignor_contract
        if contract_kind != "with_consignor":
            frappe.throw(_("Договір „{0}“ не є договором з комітентом").format(label))
        if doc.get("organization") and organization != doc.organization:
            frappe.throw(_("Договір „{0}“ не належить організації (рядок {1})").format(label, no))
        if owner != CONSIGNED:
            row.consignor_contract = None


def _check_bin(doc, row, no):
    bin_warehouse, deletion_mark, code = frappe.db.get_value(
        "Storage Bin", row.bin, ["warehouse", "deletion_mark", "code"]
    )
    if bin_warehouse != doc.get("warehouse"):
        warehouse = frappe.db.get_value("Business Unit", doc.get("warehouse"), "title") or doc.get("warehouse")
        frappe.throw(_("Комірка „{0}“ не належить складу „{1}“ (рядок {2})").format(code, warehouse, no))
    if deletion_mark:
        frappe.throw(_("Комірку „{0}“ (рядок {1}) позначено на видалення").format(code, no))


@save_check
def check_inventory_identity(doc):
    for no, row in enumerate(doc.get(pricing.TABLE) or [], start=1):
        if not row.item:
            continue
        _check_item(row, no)
        if row.item_variant:
            _check_variant(row, no)
        if row.batch:
            _check_batch(doc, row, no)
        _check_owner(doc, row, no)
        if row.bin:
            _check_bin(doc, row, no)
