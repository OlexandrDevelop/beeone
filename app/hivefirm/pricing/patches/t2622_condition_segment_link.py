# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2622: the column «Сегмент» of the conditions of an Automatic Discount becomes a link to Counterparty Segment.

Source of truth: docs/ціноутворення/автоматичні-знижки.md («Сегмент | segment | Посилання: Сегменти контрагентів»).
The column was free text, so it may hold a value that is no segment. Each value is matched with a segment by its name:
the exact name first, then the name without surrounding spaces and case. A matched value is replaced by the segment's
name; a value with no segment (or with several segments of the same name in another case) is cleared and written to
the log of the patch. The column type does not change (varchar), so no row is lost; a second run changes nothing.
"""

import frappe

CHILD = "Automatic Discount Condition"
SEGMENT = "Counterparty Segment"


def _key(value):
    return " ".join(str(value).split()).casefold()


def execute():
    if not (frappe.db.table_exists(CHILD) and frappe.db.table_exists(SEGMENT)):
        return []
    names = frappe.get_all(SEGMENT, pluck="name")
    exact = set(names)
    by_key = {}
    for name in names:
        by_key.setdefault(_key(name), []).append(name)
    rows = frappe.get_all(CHILD, filters={"segment": ["is", "set"]}, fields=["name", "parent", "idx", "segment"],
                          order_by="parent, idx")
    cleared = []
    for row in rows:
        if row.segment in exact:
            continue
        found = by_key.get(_key(row.segment), [])
        value = found[0] if len(found) == 1 else None
        frappe.db.set_value(CHILD, row.name, "segment", value, update_modified=False)
        if value is None:
            cleared.append(row)
    if cleared:
        lines = [f"{row.parent} row {row.idx}: «{row.segment}»" for row in cleared]
        message = "T-2622: segments not found, the condition values are cleared:\n" + "\n".join(lines)
        print(message)
        frappe.log_error(title="T-2622 automatic discount condition segments", message=message)
    return cleared
