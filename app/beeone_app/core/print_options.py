# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Options of a print form that an app may change for a document: the organization printed as the supplier / shipper,
VAT, the bank details of the organization, the weight line and a printed markup of the goods (`markup`, %: the goods
rows print amount × (1 + markup / 100) and price = amount / quantity, the totals add «Знижка» = the printed amount − the
document amount and «До оплати» = the document amount; the document itself does not change).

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
KEYS = ("organization", "vat", "bank", "weight", "markup")
GOODS = ("stock", "bundle")


def _hooks():
    return frappe.get_hooks(HOOK) or []


def print_options(doc, form):
    """frappe._dict(organization, vat, bank, weight) of the form for the document (also a Jinja method)."""
    out = frappe._dict(organization=doc.get("organization"), vat=True, bank=True, weight=False, markup=0)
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


def print_lines(doc, markup=0, table="inventory"):
    """Rows of the table as printed (Jinja method): [{"r": row, "price", "amount"}], the goods (not services) with the
    printed markup %; and the printed total — {"lines": [...], "total": Σ amount}. `table` may be a list of tables
    (the customer order: «Товари» and «Послуги», T-2755)."""
    lines, total = [], 0.0
    tables = [table] if isinstance(table, str) else list(table)
    for row in [row for name in tables for row in doc.get(name) or []]:
        price, amount = flt(row.get("price")), flt(row.get("amount"))
        if flt(markup) and frappe.db.get_value("Item", row.get("item"), "item_type") in GOODS:
            amount = flt(amount * (1 + flt(markup) / 100), 2)
            price = amount / flt(row.get("qty")) if flt(row.get("qty")) else price
        lines.append(frappe._dict(r=row, price=price, amount=amount))
        total += amount
    return frappe._dict(lines=lines, total=flt(total, 2))
