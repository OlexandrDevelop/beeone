# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Quick search of the items in a choice field (NOM-05): by code, name, full name, SKU and barcode.

Source: docs/номенклатура/номенклатура.md (Пошук), docs/номенклатура/штрихкоди.md.
"""

import json

import frappe

SEARCH_FIELDS = ("name", "item_code", "item_name", "full_name", "sku")
LINK_LIMIT = 20


@frappe.whitelist()
def search_link(doctype, txt, searchfield, start, page_len, filters, **kwargs):
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = dict(filters or {}) if not isinstance(filters, list) else filters
    if isinstance(filters, dict):
        filters.pop("include_disabled", None)
    txt = (txt or "").strip()
    or_filters = []
    if txt:
        or_filters = [["Item", field, "like", f"%{txt}%"] for field in SEARCH_FIELDS]
        by_barcode = frappe.get_all("Item Barcode", filters={"barcode": ["like", f"%{txt}%"]}, pluck="item", limit=LINK_LIMIT)
        if by_barcode:
            or_filters.append(["Item", "name", "in", by_barcode])
    rows = frappe.get_list(
        "Item",
        filters=filters,
        or_filters=or_filters or None,
        fields=["name", "item_name", "item_code", "sku"],
        order_by="item_name asc",
        limit_start=int(start or 0),
        limit_page_length=int(page_len or LINK_LIMIT),
    )
    return [(r.name, r.item_name, r.item_code, r.sku) for r in rows]
