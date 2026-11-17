# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Shipment: save checks of the «Майно» table (PRD-064).

Source of truth: docs/продажі/видаткова-накладна.md (section «Перевірки при записі і проведенні», «ТЧ «Майно»»).
Duplicates, a zero amount and the state on the date are checked at posting (PRD-066).
"""

import frappe
from frappe import _

from hivefirm.sales.doctype.customer_order import pricing
from hivefirm.sales.doctype.sales_shipment.sales_shipment_assets_form import (
    ASSETS,
    IN_USE,
    assets_in_other_documents,
    organization_assets,
)
from hivefirm.sales.doctype.sales_shipment.sales_shipment_items_form import SALE, _setting
from hivefirm.sales.doctype.sales_shipment.sales_shipment_registry import save_check


def _asset_title(asset):
    return frappe.db.get_value("Fixed Asset", asset, "title") or asset


@save_check
def check_assets(doc):
    rows = [row for row in (doc.get(ASSETS) or [])]
    if not rows:
        return
    if (doc.get("operation_kind") or SALE) != SALE or not _setting("use_fixed_assets"):
        frappe.throw(_("Продаж майна можливий лише у виді „Продаж“"))
    used = None
    for no, row in enumerate(rows, start=1):
        if (row.amount or 0) < 0:
            frappe.throw(_("Сума продажу майна в рядку {0} не може бути від’ємною").format(no))
        if row.vat_rate and frappe.db.get_value("VAT Rate", row.vat_rate, "deletion_mark"):
            frappe.throw(_("Ставку ПДВ (рядок {0}) позначено на видалення").format(no))
        if not row.asset:
            continue
        state, marked = frappe.db.get_value("Fixed Asset", row.asset, ["asset_state", "deletion_mark"]) or (None, 0)
        title = _asset_title(row.asset)
        if doc.get("organization") and row.asset not in organization_assets(doc.organization):
            frappe.throw(_("Майно „{0}“ не належить організації документа (рядок {1})").format(title, no))
        if marked:
            frappe.throw(_("Майно „{0}“ (рядок {1}) позначено на видалення").format(title, no))
        if state != IN_USE:
            frappe.throw(_("Майно „{0}“ не перебуває в експлуатації").format(title))
        if used is None:
            used = assets_in_other_documents(doc)
        if row.asset in used:
            frappe.throw(_("Майно „{0}“ (рядок {1}) уже використано в іншому документі").format(title, no))
