"""Documented Serial Number choices and accounting-dependent form context."""

import frappe

from beeone_app.company.settings import is_enabled
from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change


def owner_context(item):
    return (frappe.db.get_value("Item", item, ["category", "use_variants", "use_batches"], as_dict=True)
            if item else None) or frappe._dict()


@frappe.whitelist()
def get_form_context(item=None):
    frappe.has_permission("Serial Number", "read", throw=True)
    owner = owner_context(item)
    return {
        "use_item_variants": is_enabled("use_item_variants"),
        "use_batches": is_enabled("use_batches"),
        "item_uses_variants": bool(owner.use_variants),
        "item_uses_batches": bool(owner.use_batches),
    }


@choice("Serial Number", "item")
def item_choices(doc, row=None):
    return {"disabled": 0, "is_group": 0, "item_type": "stock", "use_serial_numbers": 1}


@choice("Serial Number", "item_variant")
def variant_choices(doc, row=None):
    item = doc.get("item")
    owner = owner_context(item)
    # Frappe's standard Link filter API accepts AND filters. Materialize the
    # item/category OR as eligible names, leaving search/pagination to Link search.
    names = set()
    if item and owner.use_variants:
        names.update(frappe.get_all("Item Variant", filters={"item": item, "disabled": 0}, pluck="name"))
        if owner.category:
            names.update(frappe.get_all("Item Variant", filters={"item_category": owner.category, "disabled": 0}, pluck="name"))
    return {"disabled": 0, "name": ["in", sorted(names)]}


@choice("Serial Number", "batch")
def batch_choices(doc, row=None):
    return {"disabled": 0, "item": doc.get("item") or ""}


@on_change("Serial Number", "item")
def change_item(doc, row=None):
    item = doc.get("item")
    owner = owner_context(item)
    if doc.get("item_variant"):
        variant = frappe.db.get_value("Item Variant", doc.get("item_variant"), ["item", "item_category"], as_dict=True)
        if not variant or not (variant.item == item or (owner.category and variant.item_category == owner.category)):
            doc.update({"item_variant": None})
    if doc.get("batch") and frappe.db.get_value("Item Batch", doc.get("batch"), "item") != item:
        doc.update({"batch": None})
