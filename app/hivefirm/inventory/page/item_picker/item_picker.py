# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Item Picker: the shared dialog for adding rows to the table parts of documents (SKL-075).

The page stores nothing. The server API takes the context of the calling document,
lists items with balances and returns the selected rows to the document.
Parameters, list and return behaviour are developed in SKL-076…SKL-078.
"""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.utils import flt

from hivefirm.inventory import picker
from hivefirm.inventory.platform import (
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
    """Rows of the list: item, variant, batch, bin with balances; RLS applies to the register."""
    params = _parse(params, {})
    caller_doctype = params.get("caller_doctype")
    _check_caller(caller_doctype)
    picker.validate_params(params)
    search = (params.get("search") or "")[:SEARCH_LENGTH]

    filters = {"posting_date": ["<=", frappe.utils.getdate(params["date"])]}
    if params.get("warehouse"):
        filters["warehouse"] = params["warehouse"]
    group_names = picker.item_names_in_group(params.get("item_group"))
    if group_names is not None:
        filters["item"] = ["in", group_names or [""]]
    if search:  # the full search is SKL-077
        like = f"%{search}%"
        found = frappe.get_all(
            "Item", or_filters=[["name", "like", like], ["item_name", "like", like]], pluck="name"
        )
        if group_names is not None:
            found = [n for n in found if n in group_names]
        filters["item"] = ["in", found or [""]]

    # frappe.get_list applies the permission query conditions (RLS by warehouses and organizations).
    balances = frappe.get_list(
        "Stock in Warehouses",
        filters=filters,
        fields=["item", "item_variant", "batch", "bin", "sum(qty) as stock_qty"],
        group_by="item, item_variant, batch, bin",
        order_by="item",
    )
    item_types = picker.allowed_item_types(caller_doctype)
    show_price = picker.uses_prices(caller_doctype) and _can_see_price(caller_doctype)
    rows = []
    for balance in balances:
        if frappe.db.get_value("Item", balance.item, "item_type") not in item_types:
            continue
        stock_qty = flt(balance.stock_qty)
        if params.get("only_in_stock") and stock_qty <= 0:
            continue
        rows.append(
            {
                "item": balance.item,
                "sku": frappe.db.get_value("Item", balance.item, "sku") if frappe.get_meta("Item").has_field("sku") else None,
                "item_variant": balance.item_variant or None,
                "batch": balance.batch or None,
                "bin": balance.bin or None,
                "uom": frappe.db.get_value("Item", balance.item, "stock_uom")
                if frappe.get_meta("Item").has_field("stock_uom")
                else None,
                "stock_qty": stock_qty,
                "reserve_qty": 0.0,
                "free_qty": stock_qty,
                "expected_qty": 0.0,
                "price": picker.price_of(balance.item, params, balance.item_variant) if show_price else None,
            }
        )
    return rows


@frappe.whitelist()
def transfer_to_document(caller_doctype, doc=None, selected=None):
    """Validate the selected rows and return them for the table part of the document."""
    _check_caller(caller_doctype)
    selected = _parse(selected, [])
    accepted, errors = [], []
    for index, row in enumerate(selected, start=1):
        if not row.get("item"):
            errors.append(_("Row {0}: item is required").format(index))
            continue
        if flt(row.get("qty")) <= 0:
            frappe.throw(_("Row {0}: qty must be greater than zero").format(index))
        accepted.append({"item": row["item"], **{c: row.get(c) for c in RESULT_COLUMNS}})
    return {"rows": accepted, "errors": errors}
