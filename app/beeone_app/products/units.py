# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Units of a row of a document: the base unit of the item or one of its packings (docs/номенклатура/одиниці-виміру.md).

The column `uom` of a row is a dynamic link: `uom_doctype` = «UOM» holds the base unit, «Item UOM» a packing of the item.
The user never sees `uom_doctype`, so the unit of the row is chosen from one list (`search_units`) and `resolve` turns the
chosen classifier unit («Мішок») into the packing of the item («міш», 30 кг). Every way to a row goes through `resolve`:
the form (`resolve_unit`), «При зміні» (`before_change`), the picker, the save (`validate_units`).
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

BASE = "UOM"
PACKING = "Item UOM"
# the quantity of these rows is written to the registers as it is (there is no factor in the row): the base unit only
BASE_ONLY = (
    "Processor Report Product", "Processor Report Material", "Toller Report Product", "Toller Report Material",
)
# tables whose `uom` is a plain link to the classifier and whose factor follows it
LINK_TABLES = ("Bill of Materials Item", "Item Bundle Item", "Piecework Order Row")
ITEM_FIELDS = ("item", "component")


def _get(obj, key, default=None):
    value = obj.get(key) if hasattr(obj, "get") else getattr(obj, key, None)
    return default if value is None else value


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        obj.set(key, value)


def item_field(meta):
    return next((name for name in ITEM_FIELDS if meta.has_field(name)), None)


def resolve(item, value):
    """{"uom_doctype", "uom", "conversion_factor"} of a unit of the item, or None when the item does not have it.

    `value` is a unit of the classifier or the name of a packing. An enabled packing goes first; a disabled one is still
    found, for the documents that already hold it (the list of the choice does not offer it).
    """
    if not item or not value:
        return None
    if value == frappe.db.get_value("Item", item, "stock_uom"):
        return {"uom_doctype": BASE, "uom": value, "conversion_factor": 1.0}
    for filters in ({"name": value, "item": item}, {"item": item, "uom": value}):
        found = frappe.get_all(PACKING, filters=filters, fields=["name", "conversion_factor"], order_by="disabled asc, creation asc", limit=1)
        if found:
            return {"uom_doctype": PACKING, "uom": found[0].name, "conversion_factor": flt(found[0].conversion_factor) or 1.0}
    return None


def classifier_unit(row):
    """The classifier unit of a row («Мішок» for the packing «міш (30 кг)»): for documents that keep only a plain link to it."""
    uom = _get(row, "uom")
    if uom and _get(row, "uom_doctype") == PACKING:
        return frappe.db.get_value(PACKING, uom, "uom")
    return uom


def units_of(item, base_only=False):
    """The units offered for the item: the base one first, then the enabled packings: [{uom, factor, base}]."""
    stock_uom = frappe.db.get_value("Item", item, "stock_uom") if item else None
    if not stock_uom:
        return []
    units = [{"uom": stock_uom, "factor": 1.0, "base": 1}]
    if not base_only:
        for packing in frappe.get_all(PACKING, filters={"item": item, "disabled": 0}, fields=["uom", "conversion_factor"], order_by="creation asc"):
            if packing.uom not in [u["uom"] for u in units]:
                units.append({"uom": packing.uom, "factor": flt(packing.conversion_factor) or 1.0, "base": 0})
    return units


def not_owned(item, value, row_no=None):
    name = frappe.db.get_value("Item", item, "item_name") or item
    text = _("Одиниця „{0}“ не належить номенклатурі „{1}“").format(value, name)
    if row_no:
        text += f" ({_('рядок {0}').format(row_no)})"
    return text + ". " + _("Додайте її в картці номенклатури, розділ „Одиниці виміру“")


# ---------------------------------------------------------------- the form


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def search_units(doctype, txt, searchfield, start, page_len, filters, as_dict=False, **kwargs):
    """The list of the column `uom`: the units of the item of the row with their size in the base unit."""
    from beeone_app.products.doctype.item_uom.item_uom import format_factor

    filters = filters if isinstance(filters, dict) else {}
    units = units_of(filters.get("item"), filters.get("table") in BASE_ONLY)
    needle = (txt or "").strip().lower()
    base = units[0]["uom"] if units else None
    short = frappe.db.get_value(BASE, base, "symbol") or base if base else None
    rows = []
    for unit in units:
        symbol = frappe.db.get_value(BASE, unit["uom"], "symbol") or ""
        if needle and needle not in unit["uom"].lower() and needle not in symbol.lower():
            continue
        rows.append((unit["uom"], _("базова") if unit["base"] else f"{format_factor(unit['factor'])} {short}"))
    rows = rows[cint(start):cint(start) + (cint(page_len) or 20)]
    return [frappe._dict(name=name, description=note) for name, note in rows] if as_dict else rows


@frappe.whitelist()
def resolve_unit(item, value, table=None):
    """The unit chosen in a row of the form: {"uom_doctype", "uom", "conversion_factor", "label"}, or None."""
    found = resolve(item, value)
    if not found or (table in BASE_ONLY and found["uom_doctype"] != BASE):
        return None
    found["label"] = frappe.db.get_value(PACKING, found["uom"], "uom_name") if found["uom_doctype"] == PACKING else found["uom"]
    return found


def resolve_row(row):
    """Put the pair `uom_doctype` + `uom` of the row right; the factor is left to the caller (it needs the old one).

    Returns the resolved unit, or None when the item does not have it.
    """
    found = resolve(_get(row, "item"), _get(row, "uom"))
    if found:
        _set(row, "uom_doctype", found["uom_doctype"])
        _set(row, "uom", found["uom"])
    return found


def before_change(row):
    """Before the «При зміні» handlers of `uom`: the unit becomes one of the item; a foreign unit is put back with a message."""
    meta = getattr(row, "meta", None)
    if not meta or not meta.has_field("uom_doctype") or not _get(row, "item") or not _get(row, "uom"):
        return
    wanted = _get(row, "uom")
    found = resolve_row(row)
    if found and not (row.doctype in BASE_ONLY and found["uom_doctype"] != BASE):
        return
    if row.doctype in BASE_ONLY:
        _set(row, "uom_doctype", BASE)
        _set(row, "uom", frappe.db.get_value("Item", row.item, "stock_uom"))
        frappe.msgprint(_("У цьому документі кількість ведеться лише в базовій одиниці номенклатури"), indicator="orange")
        return
    from beeone_app.products.platform import get_document_uom

    unit = get_document_uom(row.item)
    _set(row, "uom_doctype", unit["uom_doctype"])
    _set(row, "uom", unit["uom"])
    frappe.msgprint(not_owned(row.item, wanted), indicator="orange")


def change_unit(row):
    """The unit of the row changed: the factor from the catalog, the price (if any) in proportion to the factors."""
    from decimal import Decimal

    from beeone_app.sales.doctype.customer_order import pricing

    found = resolve(_get(row, "item"), _get(row, "uom"))
    if not found:
        return
    old = pricing._dec(_get(row, "conversion_factor", 1)) or Decimal(1)
    new = pricing._dec(found["conversion_factor"])
    _set(row, "conversion_factor", float(new))
    if row.meta.has_field("price"):
        _set(row, "price", float(pricing._round2(pricing._dec(_get(row, "price")) * new / old)))


def set_default_unit(row):
    """A new item in the row: its unit for documents."""
    from beeone_app.products.platform import get_document_uom

    if not _get(row, "item"):
        return
    unit = get_document_uom(row.item)
    for name in ("uom_doctype", "uom", "conversion_factor"):
        _set(row, name, unit[name])


# ---------------------------------------------------------------- the save


def validate_units(doc, method=None):
    """Every new or changed row holds a unit of its item with the factor of the catalog, whoever filled the row.

    The rows saved before are not touched: a posted history keeps the factors it was posted with. The documents of the
    exchange with 1С are written as they came.
    """
    if frappe.flags.get("in_migration_utp") or not getattr(doc, "meta", None):
        return
    before = False
    for table in doc.meta.get_table_fields():
        meta = frappe.get_meta(table.options)
        dynamic = meta.has_field("uom_doctype") and meta.has_field("uom")
        if not dynamic and table.options not in LINK_TABLES:
            continue
        field = item_field(meta)
        rows = doc.get(table.fieldname) or []
        if not field or not rows:
            continue
        if before is False:
            before = doc.get_doc_before_save() if not doc.is_new() else None
        old = {r.name: (r.get(field), r.get("uom_doctype"), r.get("uom")) for r in (before.get(table.fieldname) or [])} if before else {}
        for row in rows:
            item, uom = row.get(field), row.get("uom")
            if not item or not uom or old.get(row.name) == (item, row.get("uom_doctype"), uom):
                continue
            if not frappe.db.exists("Item", item):
                continue  # the check of the links names it
            found = resolve(item, uom)
            if not found:
                if row.get("uom_doctype") == PACKING:
                    continue  # a packing of another item: the check of the document names it
                frappe.throw(not_owned(item, uom, row.idx))
            if table.options in BASE_ONLY and found["uom_doctype"] != BASE:
                frappe.throw(_("У цьому документі кількість ведеться лише в базовій одиниці номенклатури"))
            if dynamic:
                row.uom_doctype, row.uom = found["uom_doctype"], found["uom"]
            if found["uom_doctype"] == PACKING and meta.has_field("conversion_factor"):
                row.conversion_factor = found["conversion_factor"]


def posted_document_of(item):
    """The first posted document that holds the item in a row with a unit («Видаткова накладна № …»), or None."""
    for table in frappe.get_all("DocField", filters={"fieldname": "uom", "parenttype": "DocType"}, pluck="parent"):
        meta = frappe.get_meta(table)
        field = item_field(meta)
        if not meta.istable or not field:
            continue
        found = frappe.db.get_value(table, {field: item, "docstatus": 1}, ["parenttype", "parent"], as_dict=True)
        if found:
            return f"{_(found.parenttype)} {found.parent}"
    return None
