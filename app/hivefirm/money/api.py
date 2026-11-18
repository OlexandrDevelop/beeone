# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Money API: the picker query of «Cash Flow Item» (GRO-263).

Source: docs/гроші/статті-руху-грошових-коштів.md (Форми, Призначення).
"""

import json

import frappe
from frappe.utils import cint

SERVICE_ITEMS = ("transfer", "opening_balance")
DIRECTIONS = ("receipt", "payment")


@frappe.whitelist()
def cash_flow_item_query(doctype, txt, searchfield, start, page_len, filters):
    """`Link` query for «Cash Flow Item»: items only (no groups), without deletion mark.

    Search by `title` and `code`. `filters.direction` (`receipt`/`payment`) keeps the items of this direction
    and the items with an empty direction. The service items (`transfer`, `opening_balance`) are excluded
    unless `filters.include_service` is set. A row: name, title, parent group, direction; sorted by `title`.
    """
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = filters or {}
    direction = filters.get("direction")
    if direction not in DIRECTIONS:
        direction = None

    conditions = ["IFNULL(is_group, 0) = 0", "IFNULL(deletion_mark, 0) = 0"]
    values = {"txt": f"%{txt or ''}%", "start": cint(start), "page_len": cint(page_len) or 20}
    conditions.append("(title LIKE %(txt)s OR name LIKE %(txt)s OR code LIKE %(txt)s)")
    if direction:
        conditions.append("(IFNULL(direction, '') IN ('', %(direction)s))")
        values["direction"] = direction
    if not cint(filters.get("include_service")):
        conditions.append("IFNULL(predefined_id, '') NOT IN %(service)s")
        values["service"] = SERVICE_ITEMS

    return frappe.db.sql(
        f"""
        SELECT name, title, IFNULL(parent_item, '') AS parent_item, IFNULL(direction, '') AS direction
        FROM `tabCash Flow Item`
        WHERE {" AND ".join(conditions)}
        ORDER BY title ASC, name ASC
        LIMIT %(page_len)s OFFSET %(start)s
        """,
        values,
    )
