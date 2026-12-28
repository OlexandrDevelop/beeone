# Copyright (c) 2026, BeeOne contributors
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

from beeone_app.products.units import resolve, resolve_row
from beeone_app.inventory.platform import PICKER_DOCTYPES, PURCHASE_PICKER_DOCTYPES

LAST_GROUP_KEY = "picker_last_group"
WAREHOUSE_FIELDS = ("warehouse", "warehouse_from", "reserve_warehouse", "source_warehouse", "sender_warehouse", "target_warehouse")
WAREHOUSE_UNIT_TYPES = ("warehouse", "retail_store")
ISSUE_DOCTYPES = ("Sales Shipment", "Stock Transfer", "Stock Write-off", "Supplier Return", "Stock Reservation")
# Documents that never have a warehouse; Customer Order has one only when it reserves.
NO_WAREHOUSE_DOCTYPES = ("Supplier Invoice for Payment", "Sales Invoice for Payment")
PRICELESS_DOCTYPES = ("Stock Transfer", "Stock Write-off", "Stock Surplus", "Stock Count", "Stock Reservation")
SERVICE_ITEM_TYPES = {
    "Customer Order": ("stock", "service", "bundle"),
    "Sales Shipment": ("stock", "service", "bundle"),
    "Customer Return": ("stock", "service", "bundle"),
    "Supplier Order": ("stock", "service", "bundle"),
    "Supplier Invoice for Payment": ("stock", "service", "bundle"),
    "Sales Invoice for Payment": ("stock", "service", "bundle"),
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


# ---------------------------------------------------------------------------------------------
# List of items, search and scanner (SKL-077, docs/склад/підбір-запасів.md: «Список позицій», «Пошук», «Сканер»)
# ---------------------------------------------------------------------------------------------

WRITE_OFF_DOCTYPE = "Stock Write-off"
BIN_BARCODE_PREFIX = "BIN-"
SEARCH_LENGTH = 100
BALANCE_REGISTER = "Stock In Warehouses"
ITEM_SEARCH_FIELDS = ("item_code", "item_name", "full_name", "sku")


def _enabled(name):
    from beeone_app.company.settings import is_enabled

    return is_enabled(name)


def _key(*values):
    return tuple(v or "" for v in values)


def search_words(search):
    return [w for w in (search or "")[:SEARCH_LENGTH].split() if w]


def clean_code(code):
    """Scanner suffixes (spaces, line breaks) are dropped."""
    return (code or "").strip()


def find_barcode(code):
    """Item Barcode record of a scanned code as {item, item_variant, batch, uom, qty}, or None.

    A weighed code (EAN-13, prefix 20–29) is found by the template with a zero weight; qty is the weight in kg.
    """
    from beeone_app.retail import barcodes

    code = clean_code(code)
    if not code:
        return None
    fields = ["item", "item_variant", "batch", "uom"]
    found = frappe.db.get_value("Item Barcode", {"barcode": code}, fields, as_dict=True)
    qty = 1.0
    if not found and barcodes.is_weight_barcode(code) and barcodes.ean13_check_digit(code[:12]) == int(code[12]):
        template = code[:7] + "00000"
        template += str(barcodes.ean13_check_digit(template))
        found = frappe.db.get_value("Item Barcode", {"barcode": template}, fields, as_dict=True) or frappe.db.get_value(
            "Item Barcode", {"barcode": code[:7]}, fields, as_dict=True
        )
        qty = int(code[7:12]) / 1000
    if not found:
        return None
    return {
        "item": found.item,
        "item_variant": found.item_variant or None,
        "batch": found.batch or None,
        "uom": found.uom or None,
        "qty": qty,
    }


def _word_items(word):
    """Items whose code, name, full name, article or barcode contains the word."""
    like = f"%{word}%"
    names = set(
        frappe.get_all("Item", or_filters=[[f, "like", like] for f in ITEM_SEARCH_FIELDS], pluck="name")
    )
    names.update(frappe.get_all("Item Barcode", filters={"barcode": word}, pluck="item"))
    return names


def search_items(search):
    """Items that match every word of the search; None when the search is empty."""
    words = search_words(search)
    if not words:
        return None
    found = None
    for word in words:
        names = _word_items(word)
        found = names if found is None else found & names
    return found or set()


def selected_from_barcode(code):
    """The row for the selection added by a barcode (search item 4 / scanner): qty 1 or the qty of the barcode."""
    hit = find_barcode(code)
    if not hit:
        return None
    item = hit["item"]
    return {
        "item": item,
        "item_variant": hit["item_variant"],
        "batch": hit["batch"],
        "bin": None,
        "uom": hit["uom"] or frappe.db.get_value("Item", item, "stock_uom"),
        "qty": hit["qty"],
    }


def unit_factor(item, uom, stock_uom):
    """Base units in one `uom` of the item; the base unit is 1."""
    if not uom or uom == stock_uom:
        return 1.0
    factor = frappe.db.get_value("Item UOM", {"item": item, "uom": uom, "disabled": 0}, "conversion_factor")
    return flt(factor) or 1.0


def selection_unit(params, item, stock_uom):
    """Unit of the choice: params["uom"] is a unit for all items that have it, or a dict {item: unit}."""
    wanted = params.get("uom")
    if isinstance(wanted, dict):
        wanted = wanted.get(item)
    if wanted and wanted != stock_uom and not frappe.db.exists("Item UOM", {"item": item, "uom": wanted, "disabled": 0}):
        wanted = None
    return wanted or stock_uom


def item_units(item, stock_uom):
    units = [stock_uom] if stock_uom else []
    units += frappe.get_all("Item UOM", filters={"item": item, "disabled": 0}, pluck="uom", order_by="creation")
    return list(dict.fromkeys(units))


def _candidate_items(params):
    """Items (not groups, not disabled, of the allowed types, in the group, found by the search)."""
    filters = {
        "is_group": 0,
        "disabled": 0,
        "item_type": ["in", list(allowed_item_types(params["caller_doctype"]))],
    }
    if params.get("only_items"):
        filters["name"] = ["in", list(params["only_items"])]
    group_names = item_names_in_group(params.get("item_group"))
    if group_names is not None:
        if "name" in filters:
            group_names = [n for n in group_names if n in filters["name"][1]]
        filters["name"] = ["in", group_names or [""]]
    found = search_items(params.get("search"))
    if found is not None:
        names = filters.get("name", ["in", None])[1]
        names = [n for n in found if names is None or n in names]
        filters["name"] = ["in", names or [""]]
    return frappe.get_all(
        "Item",
        filters=filters,
        fields=["name", "sku", "stock_uom", "use_variants", "use_batches", "category"],
        order_by="item_name, name",
    )


def _balances(params, items):
    """{(item, variant, batch, bin): qty} of the register «Stock In Warehouses»; RLS by get_list."""
    if not items:
        return {}
    filters = {"posting_date": ["<=", frappe.utils.getdate(params["date"])], "item": ["in", items]}
    if params.get("warehouse"):
        filters["warehouse"] = params["warehouse"]
    rows = frappe.get_list(
        BALANCE_REGISTER,
        filters=filters,
        fields=["item", "item_variant", "batch", "bin", {"SUM": "qty", "as": "qty"}],
        group_by="item, item_variant, batch, bin",
        limit_page_length=0,
    )
    return {_key(r.item, r.item_variant, r.batch, r.bin): flt(r.qty) for r in rows}


def _reserves(params, items):
    """{(item, variant, batch): qty} reserved for customer orders (register «Stock», rows with an order)."""
    if not items:
        return {}
    filters = {
        "posting_date": ["<=", frappe.utils.getdate(params["date"])],
        "item": ["in", items],
        "customer_order": ["is", "set"],
    }
    if params.get("warehouse"):
        filters["warehouse"] = params["warehouse"]
    rows = frappe.get_list(
        "Stock",
        filters=filters,
        fields=["item", "item_variant", "batch", {"SUM": "qty", "as": "qty"}],
        group_by="item, item_variant, batch",
        limit_page_length=0,
    )
    return {_key(r.item, r.item_variant, r.batch): flt(r.qty) for r in rows}


def _expected(params, items):
    """{(item, variant): qty} still expected from suppliers (balance of the register of supplier orders)."""
    if not items:
        return {}
    rows = frappe.get_all(
        "Supplier Orders Register",
        filters={"posting_date": ["<=", frappe.utils.getdate(params["date"])], "item": ["in", items]},
        fields=["item", "item_variant", {"SUM": "qty", "as": "qty"}],
        group_by="item, item_variant",
        limit_page_length=0,
    )
    return {_key(r.item, r.item_variant): flt(r.qty) for r in rows}


def _addressed(warehouse):
    return bool(warehouse and _enabled("use_storage_bins") and frappe.db.get_value("Business Unit", warehouse, "use_bins"))


def _variants_of(item):
    filters = [["disabled", "=", 0]]
    or_filters = [["item", "=", item.name]]
    if item.category:
        or_filters.append(["item_category", "=", item.category])
    return frappe.get_all("Item Variant", filters=filters, or_filters=or_filters, pluck="name")


def picker_rows(params):
    """Rows of the list «Список позицій»: item [, variant] [, batch] [, bin] with balance, reserve, expected, price."""
    caller = params["caller_doctype"]
    items = _candidate_items(params)
    names = [i.name for i in items]
    balances = _balances(params, names)
    reserves = _reserves(params, names) if _enabled("use_reservation") else None
    expected = _expected(params, names)
    show_price = uses_prices(caller) and params.get("show_price", 1)
    by_variants = _enabled("use_item_variants")
    by_batches = _enabled("use_batches") and caller == WRITE_OFF_DOCTYPE
    by_bins = _addressed(params.get("warehouse"))

    by_item = {}
    for (item, variant, batch, bin), qty in balances.items():
        by_item.setdefault(item, []).append((variant, batch, bin, qty))

    rows = []
    for item in items:
        split_variant = by_variants and item.use_variants
        split_batch = by_batches and item.use_batches
        merged = {}
        for variant, batch, bin, qty in by_item.get(item.name, []):
            key = (variant if split_variant else "", batch if split_batch else "", bin if by_bins else "")
            merged[key] = merged.get(key, 0.0) + qty
        if split_variant and not params.get("only_in_stock"):
            for variant in _variants_of(item):
                merged.setdefault((variant, "", ""), 0.0)
        if not merged:
            merged[("", "", "")] = 0.0
        uom = selection_unit(params, item.name, item.stock_uom)
        factor = unit_factor(item.name, uom, item.stock_uom)
        for (variant, batch, bin), qty in sorted(merged.items()):
            if params.get("only_in_stock") and qty <= 0:
                continue
            row = {
                "item": item.name,
                "sku": item.sku,
                "item_variant": variant or None,
                "batch": batch or None,
                "bin": bin or None,
                "uom": uom,
                "uoms": item_units(item.name, item.stock_uom) if _enabled("use_multiple_uom") else [uom],
                "stock_qty": qty / factor,
            }
            if reserves is not None:
                # the reserve has no bin: it is shown on the rows of the item without the bin split
                reserved = 0.0
                if not by_bins:
                    reserved = sum(
                        q
                        for (i, v, b), q in reserves.items()
                        if i == item.name and (not split_variant or v == (variant or ""))
                        and (not split_batch or b == (batch or ""))
                    )
                row["reserve_qty"] = reserved / factor
                row["free_qty"] = row["stock_qty"] - row["reserve_qty"]
            else:
                row["free_qty"] = row["stock_qty"]
            row["expected_qty"] = (
                sum(q for (i, v), q in expected.items() if i == item.name and (not split_variant or v == (variant or "")))
                / factor
            )
            row["price"] = price_of(item.name, params, variant or None, factor) if show_price else None
            rows.append(row)
    return rows


def search_result(params):
    """A barcode match of the search adds the position to the selection at once (None when no barcode matched)."""
    search = clean_code((params.get("search") or "")[:SEARCH_LENGTH])
    return selected_from_barcode(search) if search else None


def scan(params, code):
    """Scanner mode: item barcode adds one unit (or the quantity of the barcode); a bin barcode sets the current bin;
    a serial number barcode goes to the serial numbers of the row; an unknown barcode beeps."""
    check_caller(params.get("caller_doctype"))
    code = clean_code(code)
    selected = selected_from_barcode(code)
    if selected:
        if params.get("current_bin"):
            selected["bin"] = params["current_bin"]
        return {"selected": selected, "beep": False}
    storage_bin = frappe.db.get_value(
        "Storage Bin", {"barcode": code, "is_group": 0, "deletion_mark": 0}, ["name", "title", "warehouse"], as_dict=True
    )
    if storage_bin:
        return {
            "current_bin": storage_bin.title or storage_bin.name,
            "current_bin_name": storage_bin.name,
            "warehouse": storage_bin.warehouse,
            "beep": False,
        }
    serial = frappe.db.get_value(
        "Serial Number", {"serial_number": code, "disabled": 0}, ["name", "serial_number", "item", "item_variant", "batch"], as_dict=True
    ) or frappe.db.get_value(
        "Serial Number", {"name": code, "disabled": 0}, ["name", "serial_number", "item", "item_variant", "batch"], as_dict=True
    )
    if serial:
        return {
            "serial_number": serial.serial_number or serial.name,
            "serial_number_name": serial.name,
            "item": serial.item,
            "item_variant": serial.item_variant or None,
            "batch": serial.batch or None,
            "beep": False,
        }
    return {"beep": True, "message": _("Штрихкод „{0}“ не знайдено").format(code)}


# ---------------------------------------------------------------------------------------------
# Result and return to the document (SKL-078, docs/склад/підбір-запасів.md: «Вибрані позиції», «Алгоритм повернення»)
# ---------------------------------------------------------------------------------------------

TABLE = "inventory"
CONTEXT_KEY = "picker_active_document"
RESULT_FIELDS = ("item", "item_variant", "batch", "bin", "uom", "qty", "price")


def qty_field(child_meta):
    """Quantity column of the table part: `qty`, or `actual_qty` in the stock count."""
    for field in ("qty", "actual_qty"):
        if child_meta.has_field(field):
            return field
    return None


def bin_field(child_meta):
    for field in ("bin", "bin_from"):
        if child_meta.has_field(field):
            return field
    return None


def _item_title(item):
    return frappe.db.get_value("Item", item, "item_name") or item


def validate_uom(item, uom, stock_uom=None):
    """Only the units of the item: its base unit or an Item UOM record of the item."""
    stock_uom = stock_uom or frappe.db.get_value("Item", item, "stock_uom")
    if not uom or uom == stock_uom:
        return
    if not frappe.db.exists("Item UOM", {"item": item, "uom": uom, "disabled": 0}):
        frappe.throw(_("Одиниця „{0}“ не належить номенклатурі „{1}“").format(uom, _item_title(item)))


def validate_owner(row, item):
    """Variant and batch must belong to the item of the row."""
    variant = row.get("item_variant")
    if variant:
        owner = frappe.db.get_value("Item Variant", variant, "item")
        category = frappe.db.get_value("Item Variant", variant, "item_category")
        item_category = frappe.db.get_value("Item", item, "category")
        if owner != item and not (not owner and category and category == item_category):
            frappe.throw(_("Характеристика „{0}“ не належить номенклатурі „{1}“").format(variant, _item_title(item)))
    batch = row.get("batch")
    if batch and frappe.db.get_value("Item Batch", batch, "item") != item:
        frappe.throw(_("Партія „{0}“ не належить номенклатурі „{1}“").format(batch, _item_title(item)))


def validate_bin(storage_bin, warehouse):
    """The bin must lie in the warehouse of the document."""
    if storage_bin and warehouse and frappe.db.get_value("Storage Bin", storage_bin, "warehouse") != warehouse:
        frappe.throw(_("Комірка „{0}“ не належить складу „{1}“").format(storage_bin, warehouse))


def convert_unit(item, row, new_uom):
    """Change of the unit: qty and price are recounted through the factors of the old and the new unit."""
    stock_uom = frappe.db.get_value("Item", item, "stock_uom")
    validate_uom(item, new_uom, stock_uom)
    old = unit_factor(item, row.get("uom"), stock_uom)
    new = unit_factor(item, new_uom, stock_uom)
    out = dict(row, uom=new_uom, conversion_factor=new)
    out["qty"] = flt(row.get("qty")) * old / new
    if row.get("price") is not None:
        out["price"] = flt(row["price"]) / old * new
    return out


def _free_qty(params, row):
    """Free balance of the position in its unit, from the list of the dialog."""
    # only this item, without prices: the whole group of the dialog took seconds per row (picker_api, 2026-11-24)
    only = {**params, "uom": row.get("uom"), "only_items": [row["item"]], "item_group": None, "search": "", "show_price": 0}
    for listed in picker_rows(only):
        if (
            listed["item"] == row["item"]
            and (listed["item_variant"] or "") == (row.get("item_variant") or "")
            and (listed["batch"] or "") == (row.get("batch") or "")
            and (listed["bin"] or "") == (row.get("bin") or "")
        ):
            return listed["free_qty"]
    return None


def validate_selected(params, selected):
    """Server check of the selected positions: {"rows": valid rows, "errors": [...], "warnings": [...]}.

    A position with qty = 0 is dropped silently; a position that fails a check is skipped with a message.
    """
    caller = params.get("caller_doctype")
    check_caller(caller)
    warehouse = params.get("warehouse")
    rows, errors, warnings = [], [], []
    for index, source in enumerate(selected or [], start=1):
        row = dict(source)
        item = row.get("item")
        try:
            if not item:
                frappe.throw(_("Рядок {0}: номенклатура обов’язкова").format(index))
            data = frappe.db.get_value("Item", item, ["item_type", "stock_uom", "disabled", "is_group"], as_dict=True)
            if not data or data.is_group or data.disabled or data.item_type not in allowed_item_types(caller):
                frappe.throw(_("Номенклатура „{0}“ не підходить для документа „{1}“").format(_item_title(item), _(caller)))
            qty = flt(row.get("qty"), 3)
            if qty < 0:
                frappe.throw(_("Рядок {0}: кількість має бути більшою за нуль").format(index))
            if qty == 0:
                continue
            row["uom"] = row.get("uom") or data.stock_uom
            validate_uom(item, row["uom"], data.stock_uom)
            validate_owner(row, item)
            validate_bin(row.get("bin"), warehouse)
            row["qty"] = qty
            row["conversion_factor"] = unit_factor(item, row["uom"], data.stock_uom)
            if caller in ISSUE_DOCTYPES and warehouse:
                free = _free_qty(params, row)
                if free is not None and qty > free:
                    warnings.append(
                        _("{0}: {1}").format(_item_title(item), _("Кількість більша за вільний залишок"))
                    )
        except frappe.ValidationError as e:
            errors.append(frappe.as_unicode(e.args[0]) if e.args else str(e))
            continue
        rows.append(row)
    frappe.clear_messages()  # the messages go to the dialog as a list, not as pop-ups
    return {"rows": rows, "errors": errors, "warnings": warnings}


def _same_row(meta, line, row):
    bin_name = bin_field(meta)
    if meta.has_field("uom_doctype"):
        unit = resolve(row.get("item"), row.get("uom"))
        row = {**row, "uom": unit["uom"] if unit else row.get("uom")}
    return all(
        (line.get(f) or "") == (row.get(src) or "")
        for f, src in (("item", "item"), ("item_variant", "item_variant"), ("batch", "batch"), ("uom", "uom"))
        if meta.has_field(f)
    ) and (not bin_name or (line.get(bin_name) or "") == (row.get("bin") or ""))


def _run(doctype, fieldname, doc, line, table=TABLE):
    from beeone_app.core.forms import registry

    for handler in registry.get_on_change(doctype, f"{table}.{fieldname}"):
        handler(doc, line)


def target_table(doc, item):
    """The table part that takes the item: a service of an order of sale (T-2755) or of an invoice for payment (T-2760)
    goes to «Послуги», the rest to `inventory`."""
    if doc.doctype == "Customer Order" and doc.get("operation_kind") != "work_order":
        from beeone_app.sales.doctype.customer_order.customer_order_lines_form import table_for_item

        return table_for_item(item)
    if doc.doctype == "Sales Invoice for Payment":
        from beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_items_form import table_for_item

        return table_for_item(item)
    return TABLE


def _fill_line(doc, line, row, meta, table=TABLE):
    """The «При зміні» sequence of `item`, then the values of the dialog (qty, unit, variant, batch, bin, price)."""
    caller = doc.doctype
    _run(caller, "item", doc, line, table)
    for field in ("item_variant", "batch"):
        if meta.has_field(field) and not (field == "batch" and table != TABLE):
            line.set(field, row.get(field))
    if row.get("item_variant"):
        _run(caller, "item_variant", doc, line, table)
    name = bin_field(meta)
    if name:
        line.set(name, row.get("bin"))
    has_price = meta.has_field(PRICE_COLUMN) and row.get(PRICE_COLUMN) is not None
    if meta.has_field("uom"):
        line.set("uom", row["uom"])
        if meta.has_field("uom_doctype"):
            resolve_row(line)  # the unit of the dialog is a classifier unit: the row holds the packing of the item
        if not has_price:
            _run(caller, "uom", doc, line, table)  # reads the old factor from the row
        line.set("conversion_factor", row["conversion_factor"])
    line.set(qty_field(meta), row["qty"])
    _run(caller, "qty", doc, line, table)
    if has_price:
        line.set(PRICE_COLUMN, row[PRICE_COLUMN])
        _run(caller, "price", doc, line, table)


def transfer(doc, selected, params=None):
    """Add the selected rows to the table part of the document; returns the document and the messages."""
    from beeone_app.core.forms import recalculate_totals

    caller = doc.doctype
    params = {**(params or {}), "caller_doctype": caller, "warehouse": (params or {}).get("warehouse") or warehouse_of(doc)}
    checked = validate_selected(params, selected)
    meta = frappe.get_meta(frappe.get_meta(caller).get_field(TABLE).options)
    qty_name = qty_field(meta)
    tables = {TABLE}
    for row in checked["rows"]:
        table = target_table(doc, row["item"])
        tables.add(table)
        line = next((x for x in doc.get(table) or [] if _same_row(meta, x, row)), None)
        if line:
            line.set(qty_name, flt(line.get(qty_name)) + row["qty"])
            _run(caller, "qty", doc, line, table)
        else:
            _fill_line(doc, doc.append(table, {"item": row["item"]}), row, meta, table)
    for table in tables:
        for idx, line in enumerate(doc.get(table) or [], start=1):
            line.idx = idx
    recalculate_totals(doc)
    return {"doc": doc, "errors": checked["errors"], "warnings": checked["warnings"]}


def set_active_document(doctype, name):
    """One active document at a time: a call for another document replaces the context."""
    key = f"{CONTEXT_KEY}:{frappe.session.user}"
    current = frappe.cache().get_value(key)
    frappe.cache().set_value(key, [doctype, name])
    return current is not None and current != [doctype, name]
