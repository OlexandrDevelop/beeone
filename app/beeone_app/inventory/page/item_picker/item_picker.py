# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Item Picker: the shared dialog for adding rows to the table parts of documents (SKL-075).

The page stores nothing. The server API takes the context of the calling document,
lists items with balances and returns the selected rows to the document.
Parameters (SKL-076), list, search and scanner (SKL-077) and the return (SKL-078).
"""

from __future__ import annotations

import json

import frappe
from frappe import _

from beeone_app.inventory import picker
from beeone_app.inventory.platform import (
    COST_RIGHT,
    PICKER_DOCTYPES,
    PURCHASE_PICKER_DOCTYPES,
    PURCHASE_PRICE_RIGHT,
)

PARAMETERS = (
    "caller_doctype",
    "warehouse",
    "price_type",
    "counterparty_price_type",
    "currency",
    "exchange_rate",
    "amount_includes_vat",
    "date",
    "item_group",
    "search",
    "only_in_stock",
)
ROW_COLUMNS = (
    "item",
    "sku",
    "item_variant",
    "batch",
    "bin",
    "uom",
    "stock_qty",
    "reserve_qty",
    "free_qty",
    "expected_qty",
    "price",
)
RESULT_COLUMNS = ("qty", "uom", "item_variant", "batch", "bin")
SEARCH_LENGTH = 100


def _parse(value, default):
    if value in (None, ""):
        return default
    return json.loads(value) if isinstance(value, str) else value


def _check_caller(caller_doctype):
    """The caller must be a known DocType and the user must be able to read it."""
    if caller_doctype not in PICKER_DOCTYPES:
        frappe.throw(_("Item Picker cannot be called from {0}").format(caller_doctype))
    if not frappe.has_permission(caller_doctype, "read"):
        frappe.throw(
            _("No permission to read {0}").format(_(caller_doctype)),
            exc=frappe.PermissionError,
        )


def _can_see_price(caller_doctype):
    roles = set(frappe.get_roles())
    if "Administrator" in roles or frappe.session.user == "Administrator":
        return True
    if caller_doctype in PURCHASE_PICKER_DOCTYPES:
        return PURCHASE_PRICE_RIGHT in roles
    return True


@frappe.whitelist()
def get_picker_context(caller_doctype, doc=None):
    """Initial parameters of the dialog from the fields of the calling document (SKL-076)."""
    _check_caller(caller_doctype)
    context = picker.init_params(caller_doctype, _parse(doc, {}))
    context["show_price"] = 1 if context["show_price"] and _can_see_price(caller_doctype) else 0
    context["columns"] = picker.columns_for(caller_doctype, ROW_COLUMNS)
    return context


@frappe.whitelist()
def change_param(field, params=None, doc=None):
    """A parameter changed: server checks, the new parameters and what the list must reread."""
    params = _parse(params, {})
    _check_caller(params.get("caller_doctype"))
    if field not in PARAMETERS:
        frappe.throw(_("Unknown parameter {0}").format(field))
    return picker.apply_change(field, params, _parse(doc, {}))


@frappe.whitelist()
def get_picker_rows(params=None):
    """Rows of the list: item, variant, batch, bin with balances, reserve, expected and price (SKL-077)."""
    params = _parse(params, {})
    _check_caller(params.get("caller_doctype"))
    picker.validate_params(params)
    params["search"] = (params.get("search") or "")[:SEARCH_LENGTH]
    params["show_price"] = 1 if _can_see_price(params["caller_doctype"]) else 0
    return picker.picker_rows(params)


@frappe.whitelist()
def search_selected(params=None):
    """The position added to the selection by a barcode match of the search; None when the search is not a barcode."""
    params = _parse(params, {})
    _check_caller(params.get("caller_doctype"))
    return picker.search_result(params)


@frappe.whitelist()
def scan(params=None, barcode=None):
    """Scanner mode: item (+1 or the quantity of the barcode), bin (current bin), serial number or unknown (beep)."""
    params = _parse(params, {})
    _check_caller(params.get("caller_doctype"))
    return picker.scan(params, barcode)


@frappe.whitelist()
def validate_selected(params=None, selected=None):
    """Server check of the selected positions of the dialog: valid rows, errors and warnings (SKL-078)."""
    params = _parse(params, {})
    _check_caller(params.get("caller_doctype"))
    picker.validate_params(params)
    return picker.validate_selected(params, _parse(selected, []))


@frappe.whitelist()
def change_unit(item, row=None, uom=None):
    """Change of the unit of a selected position: qty and price are recounted through the factors."""
    return picker.convert_unit(item, _parse(row, {}), uom)


@frappe.whitelist()
def transfer_to_document(caller_doctype, doc=None, selected=None, params=None):
    """Return the selected positions into the table part of the document (SKL-078).

    The rows are added (or `qty` of the same row grows) with the «При зміні» sequence of `item`, totals are recounted.
    A row that fails the check is not added; `errors` is a list, the rest of the rows is added.
    Returns the document with the new table part, `errors` and `warnings`.
    """
    _check_caller(caller_doctype)
    values = _parse(doc, {})
    values["doctype"] = caller_doctype
    document = frappe.get_doc(values)
    picker.set_active_document(caller_doctype, document.name)
    result = picker.transfer(document, _parse(selected, []), _parse(params, {}))
    return {"doc": result["doc"].as_dict(), "errors": result["errors"], "warnings": result["warnings"]}
