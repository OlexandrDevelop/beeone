# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Print form «Звіт про використання давальницької сировини» (VYR-021): raw material received / used / left.

Source of truth: docs/виробництво/звіт-давальцю.md (section «Друковані форми»).
Received material is the balance of the off-balance account 022 of the customer (see toller_report_form.received_balances).
A posted report has already written its quantity off 022, so the balance on its date is the remainder and
received = remainder + used; for a draft received = balance and remainder = balance - used.
"""

import frappe
from frappe.utils import flt


def build_context(doc):
    """Rows {item_name, uom, received, used, left} of the raw material of the report, grouped by item."""
    from beeone_app.manufacturing.doctype.toller_report.toller_report_form import received_balances

    if isinstance(doc, str):
        doc = frappe.get_doc("Toller Report", doc)
    balances = received_balances(doc)
    posted = doc.docstatus == 1
    rows, index = [], {}
    for row in doc.get("materials_used") or []:
        if row.item not in index:
            index[row.item] = {"item": row.item, "uom": _uom(row), "used": 0.0}
            rows.append(index[row.item])
        index[row.item]["used"] += flt(row.quantity, 3)
    for line in rows:
        balance = flt(balances.get(line["item"], {}).get("quantity"), 3)
        line["item_name"] = frappe.db.get_value("Item", line["item"], "item_name") or line["item"]
        line["received"] = balance + line["used"] if posted else balance
        line["left"] = balance if posted else balance - line["used"]
    return rows


def _uom(row):
    if not row.uom:
        return ""
    if row.get("uom_doctype") == "Item UOM":
        return frappe.db.get_value("Item UOM", row.uom, "uom_name") or row.uom
    return frappe.db.get_value("UOM", row.uom, "symbol") or row.uom


def toller_report_lines(doc):
    """Jinja method of the print form: the rows of build_context (frappe.call in a template takes keyword args only)."""
    return build_context(doc)
