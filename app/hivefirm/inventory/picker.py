# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Item Picker call parameters (SKL-076, docs/склад/підбір-запасів.md).

Initial values from the calling document, server checks of the warehouse and the
price types, price recalculation (А1 / А1з), group hierarchy and the remembered group.
The dialog stores nothing except the last group of the user.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import flt

from hivefirm.inventory.platform import PICKER_DOCTYPES, PURCHASE_PICKER_DOCTYPES

LAST_GROUP_KEY = "picker_last_group"
WAREHOUSE_FIELDS = ("warehouse", "reserve_warehouse", "source_warehouse", "sender_warehouse", "target_warehouse")
WAREHOUSE_UNIT_TYPES = ("warehouse", "retail_store")
ISSUE_DOCTYPES = ("Sales Shipment", "Stock Transfer", "Stock Write-off", "Supplier Return", "Stock Reservation")
# Documents that never have a warehouse; Customer Order has one only when it reserves.
NO_WAREHOUSE_DOCTYPES = ("Supplier Invoice for Payment",)
PRICELESS_DOCTYPES = ("Stock Transfer", "Stock Write-off", "Stock Surplus", "Stock Count", "Stock Reservation")
SERVICE_ITEM_TYPES = {
    "Customer Order": ("stock", "service", "bundle"),
    "Sales Shipment": ("stock", "service", "bundle"),
    "Customer Return": ("stock", "service", "bundle"),
    "Supplier Order": ("stock", "service", "bundle"),
    "Supplier Invoice for Payment": ("stock", "service", "bundle"),
    "Purchase Receipt": ("stock", "service", "bundle"),
}
PRICE_COLUMN = "price"
RESULT_PRICE_FIELDS = ("price_type", "counterparty_price_type", "currency", "exchange_rate", "amount_includes_vat")


def check_caller(caller_doctype):
    if caller_doctype not in PICKER_DOCTYPES:
        frappe.throw(_("Item Picker cannot be called from {0}").format(caller_doctype))


def warehouse_of(doc):
    for field in WAREHOUSE_FIELDS:
        if doc.get(field):
            return doc.get(field)
    return None


def uses_prices(caller_doctype):
    return caller_doctype not in PRICELESS_DOCTYPES


def uses_warehouse(caller_doctype, doc=None):
    if caller_doctype in NO_WAREHOUSE_DOCTYPES:
        return False
    if caller_doctype == "Customer Order":
        return bool(warehouse_of(doc or {}))
    return True


def warehouse_required(caller_doctype, doc=None):
    return uses_warehouse(caller_doctype, doc)


def allowed_item_types(caller_doctype):
    """Item types allowed for the caller: stock only, plus service/bundle for sales and purchase."""
    return SERVICE_ITEM_TYPES.get(caller_doctype, ("stock",))


def columns_for(caller_doctype, columns):
    """The result columns of the list; the price columns only for documents with prices."""
    return [c for c in columns if c != PRICE_COLUMN or uses_prices(caller_doctype)]


def last_group(user=None):
    return frappe.defaults.get_user_default(LAST_GROUP_KEY, user or frappe.session.user) or None


def remember_group(item_group, user=None):
    """Remember the last group of the user; the root (empty) clears it."""
    user = user or frappe.session.user
    if item_group:
        validate_group(item_group)
        frappe.defaults.set_user_default(LAST_GROUP_KEY, item_group, user)
    else:
        frappe.defaults.clear_user_default(LAST_GROUP_KEY, user)


def init_params(caller_doctype, doc):
    """Initial parameters of the dialog from the calling document (SKL-076 item 1)."""
    check_caller(caller_doctype)
    doc = doc or {}
    purchase = caller_doctype in PURCHASE_PICKER_DOCTYPES
    prices = uses_prices(caller_doctype)
    group = last_group()
    if group and not frappe.db.get_value("Item", group, "is_group"):
        group = None
    return {
        "caller_doctype": caller_doctype,
        "warehouse": warehouse_of(doc) if uses_warehouse(caller_doctype, doc) else None,
        "warehouse_required": 1 if warehouse_required(caller_doctype, doc) else 0,
        "warehouse_read_only": 1 if warehouse_of(doc) and doc.get("warehouse_locked") else 0,
        "price_type": doc.get("price_type") if prices and not purchase else None,
        "counterparty_price_type": doc.get("counterparty_price_type") if prices and purchase else None,
        "currency": doc.get("currency"),
        "exchange_rate": doc.get("exchange_rate"),
        "amount_includes_vat": 1 if doc.get("amount_includes_vat") else 0,
        "date": doc.get("date") or doc.get("posting_date") or frappe.utils.now_datetime(),
        "item_group": group,
        "search": "",
        "only_in_stock": 1 if caller_doctype in ISSUE_DOCTYPES else 0,
        "item_types": list(allowed_item_types(caller_doctype)),
        "show_price": 1 if prices else 0,
    }


def validate_warehouse(warehouse, caller_doctype, doc=None):
    """Server check of the type and the rights; required for stock movement documents."""
    if not warehouse:
        if warehouse_required(caller_doctype, doc):
            frappe.throw(_("Warehouse is required"))
        return None
    unit_type = frappe.db.get_value("Business Unit", warehouse, "unit_type")
    if unit_type not in WAREHOUSE_UNIT_TYPES:
        frappe.throw(_("{0} is not a warehouse or a retail store").format(warehouse))
    if not frappe.has_permission("Business Unit", "read", doc=warehouse):
        frappe.throw(_("No permission to read {0}").format(warehouse), exc=frappe.PermissionError)
    return warehouse


def validate_counterparty_price_type(counterparty_price_type, doc):
    """The owner of the counterparty price type must be the counterparty of the document."""
    if not counterparty_price_type:
        return None
    owner = frappe.db.get_value("Counterparty Price Type", counterparty_price_type, "counterparty")
    counterparty = (doc or {}).get("counterparty") or (doc or {}).get("supplier")
    if counterparty and owner != counterparty:
        frappe.throw(
            _("Counterparty price type {0} does not belong to counterparty {1}").format(
                counterparty_price_type, counterparty
            )
        )
    return counterparty_price_type


def validate_group(item_group):
    if item_group and not frappe.db.get_value("Item", item_group, "is_group"):
        frappe.throw(_("{0} is not an item group").format(item_group))
    return item_group


def validate_params(params, doc=None):
    """Server validation of the whole parameter set (also when the result returns to the document)."""
    check_caller(params.get("caller_doctype"))
    doc = doc or {}
    validate_warehouse(params.get("warehouse"), params["caller_doctype"], {**doc, **params})
    validate_counterparty_price_type(params.get("counterparty_price_type"), doc)
    validate_group(params.get("item_group"))
    if not params.get("date"):
        frappe.throw(_("Date is required"))


def group_items(item_group):
    """The group and all its descendants, hierarchically (groups are Items with is_group)."""
    names, frontier = [item_group], [item_group]
    while frontier:
        children = frappe.get_all("Item", filters={"parent_item": ["in", frontier]}, pluck="name")
        children = [c for c in children if c not in names]
        names.extend(children)
        frontier = children
    return names


def item_names_in_group(item_group):
    """Item names under the group; an empty group is the root and does not restrict."""
    if not item_group:
        return None
    return [n for n in group_items(item_group) if n != item_group]


def price_of(item, params, item_variant=None, conversion_factor=1.0):
    """Price of the item at `date` by the price type (А1) or the counterparty price type (А1з)."""
    when = params.get("date")
    if params.get("counterparty_price_type"):
        doctype, type_field, type_value = "Counterparty Item Price", "counterparty_price_type", params["counterparty_price_type"]
    elif params.get("price_type"):
        doctype, type_field, type_value = "Item Price", "price_type", params["price_type"]
    else:
        return None
    filters = {type_field: type_value, "item": item, "period": ["<=", when]}
    if item_variant:
        filters["item_variant"] = ["in", [item_variant, ""]]
    rows = frappe.get_all(
        doctype,
        filters=filters,
        fields=["price", "conversion_factor"],
        order_by="period desc, creation desc",
        limit=1,
    )
    if not rows:
        return None
    # price is stored per its own unit; convert to the unit of the choice
    return flt(rows[0].price) / (flt(rows[0].conversion_factor) or 1.0) * (flt(conversion_factor) or 1.0)


def recalc_prices(rows, params):
    """New prices for the listed rows; quantities of the selection are untouched."""
    return [{**r, PRICE_COLUMN: price_of(r["item"], params, r.get("item_variant"))} for r in rows]


def apply_change(field, params, doc=None):
    """Reaction to a change of a parameter; returns the new params and what to reread."""
    params = dict(params)
    validate_params(params, doc)
    reread = []
    if field == "warehouse":
        reread = ["stock_qty", "reserve_qty", "free_qty", "expected_qty"]
    elif field in ("price_type", "counterparty_price_type"):
        reread = [PRICE_COLUMN]
    elif field == "date":
        reread = ["stock_qty", "reserve_qty", "free_qty", "expected_qty", PRICE_COLUMN]
    elif field == "item_group":
        params["search"] = ""
        remember_group(params.get("item_group"))
        reread = ["list"]
    elif field == "only_in_stock":
        reread = ["list"]
    elif field in ("currency", "exchange_rate", "amount_includes_vat"):
        frappe.throw(_("{0} is read-only in the Item Picker").format(field))
    return {"params": params, "reread": reread}
