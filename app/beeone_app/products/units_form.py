# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""«При зміні» of the unit (and of the item, where nothing fills the unit) of the tables without handlers of their own."""

import frappe

from beeone_app.core.forms import on_change, registry
from beeone_app.products import units

# (document, table, does the item fill the unit)
TABLES = (
    ("Consignor Report", "inventory", True),
    ("Commission Agent Report", "inventory", True),
    ("Production", "products", True),
    ("Production", "materials", True),
    ("Production Order", "products", True),
    ("Production Order", "materials", True),
)


def _own(doctype, key):
    return bool(registry._on_change.get(doctype, {}).get(key))


def _unit_changed(doctype, table):
    def handler(doc, row=None):
        if row is None:
            return
        units.change_unit(row)
        for next_handler in registry.get_on_change(doctype, f"{table}.qty"):
            next_handler(doc, row=row)

    return handler


def _item_changed(doctype, table):
    def handler(doc, row=None):
        if row is not None:
            units.set_default_unit(row)

    return handler


for _doctype, _table, _fills in TABLES:
    if not _own(_doctype, f"{_table}.uom"):
        on_change(_doctype, f"{_table}.uom")(_unit_changed(_doctype, _table))
    if _fills and not _own(_doctype, f"{_table}.item"):
        on_change(_doctype, f"{_table}.item")(_item_changed(_doctype, _table))


# ---------------------------------------------------------------- plain links to the classifier

LINK_TABLES = (("Bill of Materials", "materials"), ("Item Bundle", "components"), ("Piecework Order", "works"))


def _link_unit_changed(doc, row=None):
    """Only the factor follows the unit (the bill of materials, the bundle, the piecework order)."""
    if row is None:
        return
    field = units.item_field(row.meta)
    found = units.resolve(row.get(field), row.get("uom")) if field else None
    if found:
        row.conversion_factor = found["conversion_factor"]


def _link_item_changed(doc, row=None):
    if row is None:
        return
    item = row.get(units.item_field(row.meta))
    if item:
        row.uom = frappe.db.get_value("Item", item, "stock_uom")
        row.conversion_factor = 1


for _doctype, _table in LINK_TABLES:
    if not _own(_doctype, f"{_table}.uom"):
        on_change(_doctype, f"{_table}.uom")(_link_unit_changed)
    _field = "component" if _doctype == "Item Bundle" else "item"
    if not _own(_doctype, f"{_table}.{_field}"):
        on_change(_doctype, f"{_table}.{_field}")(_link_item_changed)


# the product of the bill of materials: the unit is in the header
if not _own("Bill of Materials", "item"):

    @on_change("Bill of Materials", "item")
    def on_change_bom_item(doc, row=None):
        if doc.get("item"):
            doc.uom = frappe.db.get_value("Item", doc.item, "stock_uom")
            doc.conversion_factor = 1


if not _own("Bill of Materials", "uom"):

    @on_change("Bill of Materials", "uom")
    def on_change_bom_uom(doc, row=None):
        found = units.resolve(doc.get("item"), doc.get("uom"))
        if found:
            doc.conversion_factor = found["conversion_factor"]
