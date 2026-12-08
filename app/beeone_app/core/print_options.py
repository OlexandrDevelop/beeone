# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Options of a print form that an app may change for a document: the organization printed as the supplier / shipper,
VAT, the bank details of the organization and the weight line.

An app lists functions in the hook `print_options` of its hooks.py:

	print_options = ["my_app.prints.print_options"]

	def print_options(doc, form):  # form: "customer_order", "customer_order_1c", "invoice_for_payment", "skladska", "ttn"
		return {"organization": "ORG-2", "vat": False}  # or None: nothing to change

The functions are called in the order of the apps; a later one overrides the keys of an earlier one. Without the hook
a form prints the organization of the document, VAT as the document counts it, the bank details and no weight line.
"""

import frappe
from frappe.utils import flt

HOOK = "print_options"
KEYS = ("organization", "vat", "bank", "weight")


def _hooks():
    return frappe.get_hooks(HOOK) or []


def print_options(doc, form):
    """frappe._dict(organization, vat, bank, weight) of the form for the document (also a Jinja method)."""
    out = frappe._dict(organization=doc.get("organization"), vat=True, bank=True, weight=False)
    for path in _hooks():
        found = frappe.get_attr(path)(doc, form)
        if found:
            out.update({k: v for k, v in found.items() if k in KEYS})
    if not out.organization:
        out.organization = doc.get("organization")
    return out


def order_weight(doc, table="inventory"):
    """Weight of the goods of the document, kg: quantity × weight of the unit of each row (Jinja method)."""
    from beeone_app.inventory.storekeeper_prints import _base_uom_and_weight

    total = 0.0
    for row in doc.get(table) or []:
        if row.get("item") and row.get("uom") and flt(row.get("qty")):
            total += flt(row.get("qty")) * _base_uom_and_weight(row)[1]
    return round(total, 3)
