# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Quick search of the items in a choice field (NOM-05): by code, name, full name, SKU and barcode.

Source: docs/номенклатура/номенклатура.md (Пошук), docs/номенклатура/штрихкоди.md.
"""

import json

import frappe

SEARCH_FIELDS = ("name", "item_code", "item_name", "full_name", "sku")
LINK_LIMIT = 20
MULTI_WORD_SCAN = 500


@frappe.whitelist()
def search_link(doctype, txt, searchfield, start, page_len, filters, **kwargs):
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = dict(filters or {}) if not isinstance(filters, list) else filters
    if isinstance(filters, dict):
        filters.pop("include_disabled", None)
    txt = (txt or "").strip()
    # several words are found in any order (T-2779): the database looks for the longest one, the rest are checked here
    words = txt.split()
    like = max(words, key=len) if len(words) > 1 else txt
    or_filters = []
    if txt:
        or_filters = [["Item", field, "like", f"%{like}%"] for field in SEARCH_FIELDS]
        by_barcode = frappe.get_all("Item Barcode", filters={"barcode": ["like", f"%{txt}%"]}, pluck="item", limit=LINK_LIMIT)
        if by_barcode:
            or_filters.append(["Item", "name", "in", by_barcode])
    start, page_len = int(start or 0), int(page_len or LINK_LIMIT)
    multi = len(words) > 1
    rows = frappe.get_list(
        "Item",
        filters=filters,
        or_filters=or_filters or None,
        fields=["name", "item_name", "item_code", "sku", "full_name"],
        order_by="item_name asc",
        limit_start=0 if multi else start,
        limit_page_length=max((start + page_len) * 20, MULTI_WORD_SCAN) if multi else page_len,
    )
    if multi:
        rows = [r for r in rows if _has_all_words(r, words)][start : start + page_len]
    return [(r.name, r.item_name, r.item_code, r.sku) for r in rows]


def _has_all_words(row, words) -> bool:
    text = " ".join(str(row.get(f) or "") for f in SEARCH_FIELDS).casefold()
    return all(word.casefold() in text for word in words)
