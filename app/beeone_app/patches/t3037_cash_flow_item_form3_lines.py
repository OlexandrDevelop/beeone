# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Form 3 lines of the predefined Cash Flow Items for existing sites (T-3037).
Source of truth: docs/гроші/статті-руху-грошових-коштів.md, docs/гроші/звіт-рух-грошових-коштів.md.

Only an empty line is filled, so a line set by the user is never overwritten. A repeated run changes nothing."""

import frappe

from beeone_app.money.data.cash_flow_items import FORM3_LINES

DOCTYPE = "Cash Flow Item"


def execute():
    if not frappe.db.table_exists(DOCTYPE) or not frappe.db.has_column(DOCTYPE, "form3_receipt_line"):
        return
    for predefined_id, (receipt_line, payment_line) in FORM3_LINES.items():
        row = frappe.db.get_value(DOCTYPE, {"predefined_id": predefined_id},
                                  ["name", "form3_receipt_line", "form3_payment_line"], as_dict=True)
        if not row:
            continue
        for field, line in (("form3_receipt_line", receipt_line), ("form3_payment_line", payment_line)):
            if line and not row[field]:
                frappe.db.set_value(DOCTYPE, row.name, field, line, update_modified=False)
