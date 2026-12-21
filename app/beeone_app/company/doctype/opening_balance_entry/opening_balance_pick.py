# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Opening Balance Entry: rows of the «Запаси» table added by picking and by the barcode scanner (KOM-193).

Source: docs/компанія/введення-початкових-залишків.md (Поведінка полів › ТЧ «Запаси»; Форми).
"""

import frappe
from frappe.utils import flt

from beeone_app.company.doctype.opening_balance_entry.opening_balance_calc import recalc_document_amount

TABLE = "inventory"


def _get(row, key, default=None):
    return row.get(key, default) if isinstance(row, dict) else getattr(row, key, default)


def _set(row, key, value):
    if isinstance(row, dict):
        row[key] = value
    else:
        setattr(row, key, value)


def renumber(doc, table=TABLE):
    """`idx` of the rows of the table: 1, 2, 3… in order."""
    for idx, row in enumerate(_get(doc, table, None) or [], start=1):
        _set(row, "idx", idx)


def unit_of(item, uom):
    """(uom_doctype, uom, conversion_factor) of a unit of the item: the main unit or a packing of the item."""
    if not uom:
        from beeone_app.products.platform import get_document_uom
        doc_uom = get_document_uom(item)
        stock_uom = doc_uom["uom"]
        if doc_uom["conversion_factor"] == 1:
            return "UOM", stock_uom, 1
        else:
            # document_uom is set, return the Item UOM record
            doc_uom_name = frappe.db.get_value(
                "Item UOM", {"item": item, "uom": stock_uom, "disabled": 0}, "name"
            )
            if doc_uom_name:
                return "Item UOM", doc_uom_name, doc_uom["conversion_factor"]
            return "UOM", stock_uom, 1
    stock_uom = frappe.db.get_value("Item", item, "stock_uom")
    if uom == stock_uom:
        return "UOM", stock_uom, 1
    packing = frappe.db.get_value(
        "Item UOM", {"item": item, "name": uom, "disabled": 0}, ["name", "conversion_factor"], as_dict=True
    ) or frappe.db.get_value(
        "Item UOM", {"item": item, "uom": uom, "disabled": 0}, ["name", "conversion_factor"], as_dict=True
    )
    if packing:
        return "Item UOM", packing.name, flt(packing.conversion_factor) or 1
    return "UOM", uom, 1


def recalc_row(doc, row):
    """А1 for a row: amount = round(qty × price, 2); then А4."""
    _set(row, "amount", round(flt(_get(row, "qty")) * flt(_get(row, "price")), 2))
    recalc_document_amount(doc)


def _new_row(doc, values):
    if hasattr(doc, "append"):
        return doc.append(TABLE, values)
    row = dict(values)
    doc.setdefault(TABLE, []).append(row)
    return row


def _add_row(doc, item, item_variant, batch, uom, qty, uom_unit=None):
    doctype, unit, factor = uom_unit or unit_of(item, uom)
    row = _new_row(
        doc,
        {
            "item": item,
            "item_variant": item_variant or None,
            "batch": batch or None,
            "uom_doctype": doctype,
            "uom": unit,
            "conversion_factor": factor,
            "qty": qty,
            "price": 0,  # the cost is not filled by picking: the user enters it
            "amount": 0,
        },
    )
    return row


def _bundle_components(item):
    bundle = frappe.db.get_value("Item Bundle", {"bundle_item": item, "disabled": 0}, "name")
    if not bundle:
        return []
    return frappe.get_all(
        "Item Bundle Item",
        filters={"parent": bundle, "parenttype": "Item Bundle"},
        fields=["component", "item_variant", "qty", "uom"],
        order_by="idx asc",
    )


def add_picked_rows(doc, rows):
    """Rows of the picking dialog `{item, item_variant, batch, uom, qty}`; a set is added by its components."""
    added = []
    for picked in rows or []:
        item = picked.get("item")
        qty = flt(picked.get("qty"))
        if frappe.db.get_value("Item", item, "item_type") == "bundle":
            for component in _bundle_components(item):
                added.append(
                    _add_row(
                        doc,
                        component.component,
                        component.item_variant,
                        None,
                        component.uom,
                        flt(component.qty) * qty,
                    )
                )
            continue
        added.append(_add_row(doc, item, picked.get("item_variant"), picked.get("batch"), picked.get("uom"), qty))
    renumber(doc)
    for row in added:
        recalc_row(doc, row)
    recalc_document_amount(doc)
    return added


def add_by_barcode(doc, barcode):
    """Scanner: the row of the barcode; the same item, variant, batch and unit gets qty + 1."""
    found = frappe.db.get_value(
        "Item Barcode", {"barcode": barcode}, ["item", "item_variant", "batch", "uom"], as_dict=True
    )
    if not found:
        frappe.throw(f"Штрихкод „{barcode}“ не знайдено")
    doctype, unit, factor = unit_of(found.item, found.uom)
    for row in _get(doc, TABLE, None) or []:
        if (
            _get(row, "item") == found.item
            and (_get(row, "item_variant") or None) == (found.item_variant or None)
            and (_get(row, "batch") or None) == (found.batch or None)
            and _get(row, "uom") == unit
        ):
            _set(row, "qty", flt(_get(row, "qty")) + 1)
            recalc_row(doc, row)
            return row
    row = _add_row(doc, found.item, found.item_variant, found.batch, found.uom, 1, (doctype, unit, factor))
    renumber(doc)
    recalc_row(doc, row)
    return row
