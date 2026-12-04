# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Shipment: «При зміні» and choices of the «Тара» table, kind «Продаж» (PRD-190).

Source of truth: docs/продажі/видаткова-накладна.md («Тара»), docs/взаєморозрахунки/регістр-зворотна-тара.md.
The deposit of the packaging is shown apart: it is not in document_amount and vat_amount (the debt is without VAT).
The movements of the table are made by a separate task.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, totals
from beeone_app.sales.doctype.customer_order import pricing

DOCTYPE = "Sales Shipment"
PACKAGING = "packaging"
SALE = "sale"
KIND_TITLES = {"sale": "Продаж", "commission_transfer": "Передача на комісію", "processing_transfer": "Передача в переробку"}


def _packaging_rows(doc):
    return list(pricing._get(doc, PACKAGING, []) or [])


def _packaging_amount(row):
    return round(float(pricing._get(row, "quantity") or 0) * float(pricing._get(row, "price") or 0), 2)


def _packaging_totals(doc):
    rows = _packaging_rows(doc)
    for row in rows:
        pricing._set(row, "amount", _packaging_amount(row))
    pricing._set(doc, "packaging_amount", round(sum(float(pricing._get(row, "amount") or 0) for row in rows), 2))


@totals(DOCTYPE)
def calc_packaging_totals(doc):
    kind = pricing._get(doc, "operation_kind")
    if _packaging_rows(doc) and kind != SALE:
        frappe.throw(f"Для виду „{KIND_TITLES.get(kind, kind)}“ ТЧ „Тара“ недоступна")
    _packaging_totals(doc)


@on_change(DOCTYPE, "packaging.item")
def on_change_packaging_item(doc, row=None):
    if row is None:
        return
    item = pricing._get(row, "item")
    pricing._set(row, "price", (frappe.db.get_value("Item", item, "deposit_price") or 0) if item else 0)
    _packaging_totals(doc)


@on_change(DOCTYPE, "packaging.quantity")
@on_change(DOCTYPE, "packaging.price")
def on_change_packaging_amount(doc, row=None):
    _packaging_totals(doc)


@choice(DOCTYPE, "packaging.item", message="Номенклатура „{значення}“ не є зворотною тарою")
def packaging_item_choice(doc, row=None):
    return {"item_type": "stock", "is_returnable_packaging": 1, "is_group": 0, "deletion_mark": 0}
