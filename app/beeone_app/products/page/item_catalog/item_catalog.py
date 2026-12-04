# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Номенклатура» — the catalog of items with balances, reserves, prices and the accounting balance.

The page stores nothing. One list of items of a group (with its subgroups) with the operative balance
(free / reserve / total / expected), the price of the chosen kind, the markup, the balance of the stock
accounts (201, 22, 26, 281, …) and the sales of 30 days; a card of one item for the side panel.
Columns the user has no right to see come back empty: the cost and the markup need «Бачити собівартість»,
the purchase price «Бачити ціни закупівлі», the accounting balance the read of «Ledger Entry».
"""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, today

from beeone_app.inventory import picker
from beeone_app.inventory.platform import COST_RIGHT, PURCHASE_PRICE_RIGHT

BALANCE_REGISTER = "Stock In Warehouses"
RESERVE_REGISTER = "Stock"
EXPECTED_REGISTER = "Supplier Orders Register"
SALES_REGISTER = "Sales Register"
PURCHASES_REGISTER = "Purchases Register"
LEDGER_REGISTER = "Ledger Entry"

# the price column: the last sale, the last purchase or a price type by its name
PRICE_LAST_SALE = "last_sale"
PRICE_LAST_PURCHASE = "last_purchase"
SALES_DAYS = 30
LAST_PRICE_DAYS = 365
FLAGS = ("in_stock", "below_min", "has_reserve", "expected", "ledger_diff", "no_price", "no_image")
SORTS = ("title", "code", "free", "reserve", "total", "expected", "price", "markup", "acc_qty", "acc_amount", "sold")
QTY_EPS = 0.0005
SEARCH_LENGTH = 100


def _read(register, **kwargs):
    """Rows of a register by get_list (its row level security); none when the user may not read the register —
    the catalog shows the rest instead of failing (a cashier has no right to the purchases, a storekeeper to the sales)."""
    if not frappe.has_permission(register, "read"):
        return []
    return frappe.get_list(register, **kwargs)


def _parse(value, default):
    if value in (None, ""):
        return default
    return json.loads(value) if isinstance(value, str) else value


def _check_read():
    if not frappe.has_permission("Item", "read"):
        frappe.throw(_("No permission to read {0}").format(_("Item")), exc=frappe.PermissionError)


def _is_admin():
    return frappe.session.user == "Administrator" or "Administrator" in frappe.get_roles()


def rights():
    roles = set(frappe.get_roles())
    admin = _is_admin()
    return {
        "cost": admin or COST_RIGHT in roles,
        "purchase": admin or PURCHASE_PRICE_RIGHT in roles,
        "ledger": bool(frappe.has_permission(LEDGER_REGISTER, "read")),
        "stock": bool(frappe.has_permission(BALANCE_REGISTER, "read")),
        "create": bool(frappe.has_permission("Item", "create")),
    }


# ---------------------------------------------------------------- context


@frappe.whitelist()
def get_context():
    """Warehouses, price kinds, the tree of groups with the item counts and the rights of the user."""
    _check_read()
    r = rights()
    warehouses = frappe.get_all(
        "Business Unit",
        filters={"unit_type": "warehouse", "deletion_mark": 0, "is_group": 0},
        fields=["name", "title"],
        order_by="title",
    )
    price_types = frappe.get_all(
        "Price Type", filters={"disabled": 0}, fields=["name", "title", "for_purchase"], order_by="title"
    )
    prices = [{"value": PRICE_LAST_SALE, "label": "Остання ціна продажу"}]
    if r["purchase"]:
        prices.append({"value": PRICE_LAST_PURCHASE, "label": "Остання ціна закупівлі"})
    prices += [
        {"value": p.name, "label": p.title}
        for p in price_types
        if r["purchase"] or not p.for_purchase
    ]
    with_prices = set(frappe.get_all("Item Price", distinct=True, pluck="price_type"))
    default_price = next((p["value"] for p in prices[1:] if p["value"] in with_prices), PRICE_LAST_SALE)
    return {
        "warehouses": warehouses,
        "prices": prices,
        "default_price": default_price,
        "tree": tree(),
        "rights": r,
        "today": today(),
    }


def tree():
    """Groups of items as [{name, title, parent, count}]; count — the items (not groups) under the group."""
    rows = frappe.get_all(
        "Item", fields=["name", "item_name", "parent_item", "is_group", "disabled"], order_by="item_name", limit_page_length=0
    )
    groups = {r.name: r for r in rows if r.is_group}
    count = dict.fromkeys(groups, 0)
    root = 0
    for r in rows:
        if r.is_group or r.disabled:
            continue
        root += 1
        parent, seen = r.parent_item, set()
        while parent in groups and parent not in seen:
            seen.add(parent)
            count[parent] += 1
            parent = groups[parent].parent_item
    return {
        "count": root,
        "groups": [
            {"name": g.name, "title": g.item_name or g.name, "parent": g.parent_item if g.parent_item in groups else None, "count": count[g.name]}
            for g in groups.values()
        ],
    }


# ---------------------------------------------------------------- rows


def _sum_by(register, items, fields, filters, date):
    """{tuple(fields): qty} of a register up to the date; RLS of the register by get_list."""
    if not items:
        return {}
    filters = {"posting_date": ["<=", date], "item": ["in", items], **filters}
    rows = _read(
        register,
        filters=filters,
        fields=[*fields, {"SUM": "qty", "as": "qty"}],
        group_by=", ".join(fields),
        order_by="",
        limit_page_length=0,
    )
    return {tuple(r[f] for f in fields): flt(r.qty) for r in rows}


ITEM_FILTER_LIMIT = 200


def _balance(register, items, group_by, filters, date):
    """{tuple(group_by): {resource: value}} of a register at the end of the date by the platform balance (its totals
    tables, as 1C; the row level rights of the register); none when the user may not read the register."""
    from frappe.beeone.registers import query as register_query

    if not items or not frappe.has_permission(register, "read"):
        return {}
    filters = dict(filters)
    if len(items) <= ITEM_FILTER_LIMIT:
        filters["item"] = list(items)
    wanted = set(items)
    out = {}
    for row in register_query.balance(register, at=date, filters=filters, group_by=group_by, resources=["qty"]):
        if row.get("item") in wanted:
            out[tuple(row.get(g) for g in group_by)] = flt(row.get("qty"))
    return out


def stock(items, date, warehouse=None, by_warehouse=False):
    """{(item[, warehouse]): {"total", "reserve", "expected"}} of the operative registers."""
    keys = ["item", "warehouse"] if by_warehouse else ["item"]
    wh = {"warehouse": warehouse} if warehouse else {}
    out = {}

    def put(key, field, qty):
        out.setdefault(key, {"total": 0.0, "reserve": 0.0, "expected": 0.0})[field] += qty

    for key, qty in _balance(BALANCE_REGISTER, items, keys, wh, date).items():
        put(key, "total", qty)
    for key, qty in _balance(RESERVE_REGISTER, items, keys, {**wh, "customer_order": ["is", "set"]}, date).items():
        put(key, "reserve", qty)
    if not by_warehouse:
        for key, qty in _balance(EXPECTED_REGISTER, items, ["item"], {}, date).items():
            put(key, "expected", qty)
    return out


def item_accounts():
    """Balance accounts with the item as the first subconto (the warehouse is the second); no account and its parent."""
    names = frappe.get_all(
        "Ledger Account Subconto",
        filters={"parenttype": "Ledger Account", "subconto_kind": "item", "idx": 1},
        pluck="parent",
    )
    accounts = frappe.get_all(
        "Ledger Account", filters={"name": ["in", names or [""]], "off_balance": 0}, fields=["name", "parent_account"]
    )
    chosen = {a.name for a in accounts}
    return sorted(a.name for a in accounts if a.parent_account not in chosen)


def ledger(items, date, warehouse=None, by_account=False):
    """{item: {"qty", "amount"}} (or {(item, account): …}) of the stock accounts at the end of the date."""
    from beeone_app.ledger import queries

    wanted = set(items)
    accounts = item_accounts()
    out = {}
    if not accounts or not wanted:
        return out
    for organization in frappe.get_all("Organization", pluck="name"):
        for row in queries.balance(organization, accounts, date, levels=(1, 2)):
            item, wh = (tuple(row["levels"]) + (None, None))[:2]
            if item not in wanted or (warehouse and wh != warehouse):
                continue
            key = (item, row["account"]) if by_account else item
            acc = out.setdefault(key, {"qty": 0.0, "amount": 0.0})
            acc["qty"] += flt(row["quantity"])
            acc["amount"] += flt(row["amount"])
    return out


LAST_PRICE_WINDOWS = (60, LAST_PRICE_DAYS)


def _last_prices(register, items, date, warehouse=None):
    """{item: (unit price, date)} of the last positive row of the sales / purchases register within a year.

    The recent window first and the year only for the items it did not find: the rows of a year of sales are read
    once for the rare items, not for all of them."""
    if not items:
        return {}
    out = {}
    pending = list(items)
    since = date
    for days in LAST_PRICE_WINDOWS:
        if not pending:
            break
        start = add_days(date, -days)
        filters = {"qty": [">", 0], "posting_date": ["between", [start, since]]}
        if len(pending) <= ITEM_FILTER_LIMIT:
            filters["item"] = ["in", pending]
        if warehouse:
            filters["warehouse"] = warehouse
        rows = _read(
            register,
            filters=filters,
            fields=["item", "qty", "amount", "posting_date"],
            order_by="posting_date desc, posting_time desc, creation desc",
            limit_page_length=0,
        )
        wanted = set(pending)
        for r in rows:
            if r.item in wanted and r.item not in out and flt(r.qty):
                out[r.item] = (flt(r.amount) / flt(r.qty), r.posting_date)
        pending = [i for i in pending if i not in out]
        since = add_days(start, -1)
    return out


def type_prices(items, price_type, date):
    """{item: price per stock unit} of the price type at the date (the base variant, the last period)."""
    if not items or not price_type:
        return {}
    rows = frappe.get_all(
        "Item Price",
        filters={"price_type": price_type, "item": ["in", items], "period": ["<=", date], "item_variant": ["in", ["", None]]},
        fields=["item", "price", "conversion_factor"],
        order_by="period desc, creation desc",
        limit_page_length=0,
    )
    out = {}
    for r in rows:
        out.setdefault(r.item, flt(r.price) / (flt(r.conversion_factor) or 1.0))
    return out


def prices(items, price, date, warehouse=None):
    if price == PRICE_LAST_SALE:
        return {k: v[0] for k, v in _last_prices(SALES_REGISTER, items, date, warehouse).items()}
    if price == PRICE_LAST_PURCHASE:
        if not rights()["purchase"]:
            return {}
        return {k: v[0] for k, v in _last_prices(PURCHASES_REGISTER, items, date, warehouse).items()}
    return type_prices(items, price, date)


def sold(items, date, warehouse=None, days=SALES_DAYS):
    """{item: {"qty", "amount"}} sold within the last days (returns subtract)."""
    if not items:
        return {}
    filters = {"item": ["in", items], "posting_date": ["between", [add_days(date, -days + 1), date]]}
    if warehouse:
        filters["warehouse"] = warehouse
    rows = _read(
        SALES_REGISTER,
        filters=filters,
        fields=["item", {"SUM": "qty", "as": "qty"}, {"SUM": "amount", "as": "amount"}],
        group_by="item",
        order_by="",
        limit_page_length=0,
    )
    return {r.item: {"qty": flt(r.qty), "amount": flt(r.amount)} for r in rows}


def _unit_cost(acc):
    return acc["amount"] / acc["qty"] if acc and acc["qty"] > QTY_EPS and acc["amount"] > 0 else None


def _passes(row, flags):
    if "in_stock" in flags and row["total"] <= QTY_EPS:
        return False
    if "below_min" in flags and not row["below_min"]:
        return False
    if "has_reserve" in flags and row["reserve"] <= QTY_EPS:
        return False
    if "expected" in flags and row["expected"] <= QTY_EPS:
        return False
    if "ledger_diff" in flags and not row["ledger_diff"]:
        return False
    if "no_price" in flags and row["price"] is not None:
        return False
    if "no_image" in flags and row["image"]:
        return False
    return True


def _sort_key(sort):
    if sort in ("title", "code"):
        field = "title" if sort == "title" else "code"
        return lambda r: (str(r[field] or "").lower(), r["name"])
    return lambda r: (r[sort] is None, r[sort] if r[sort] is not None else 0)


def _base_rows(date, warehouse, price):
    """Every item (not a group, the disabled too) with its figures; {"rows": {name: row}, "parents": {name: parent}}."""
    r = rights()
    items = frappe.get_all(
        "Item",
        fields=["name", "item_name", "item_code", "sku", "stock_uom", "image", "disabled", "min_stock", "item_type", "parent_item", "is_group"],
        limit_page_length=0,
    )
    parents = {i.name: i.parent_item for i in items}
    items = [i for i in items if not i.is_group]
    names = [i.name for i in items]
    balances = stock(names, date, warehouse) if r["stock"] else {}
    accounting = ledger(names, date, warehouse) if r["ledger"] else {}
    price_of = prices(names, price, date, warehouse)
    sales = sold(names, date, warehouse) if frappe.has_permission(SALES_REGISTER, "read") else {}
    rows = {}
    for item in items:
        bal = balances.get((item.name,), {"total": 0.0, "reserve": 0.0, "expected": 0.0})
        acc = accounting.get(item.name)
        value = price_of.get(item.name)
        cost = _unit_cost(acc)
        sale = sales.get(item.name) or {}
        free = bal["total"] - bal["reserve"]
        daily = flt(sale.get("qty")) / SALES_DAYS
        rows[item.name] = {
            "name": item.name,
            "title": item.item_name or item.name,
            "code": item.item_code,
            "sku": item.sku,
            "uom": item.stock_uom,
            "image": item.image,
            "disabled": item.disabled,
            "service": item.item_type not in ("stock", "bundle", None, ""),
            "free": free,
            "reserve": bal["reserve"],
            "total": bal["total"],
            "expected": bal["expected"],
            "min_stock": flt(item.min_stock),
            "below_min": bool(flt(item.min_stock) and free < flt(item.min_stock)) or free < -QTY_EPS,
            "price": value,
            "markup": round((value / cost - 1) * 100) if r["cost"] and value and cost else None,
            "acc_qty": acc["qty"] if acc else (0.0 if r["ledger"] else None),
            "acc_amount": acc["amount"] if acc else (0.0 if r["ledger"] else None),
            "ledger_diff": bool(r["ledger"] and r["stock"] and abs((acc["qty"] if acc else 0.0) - bal["total"]) > QTY_EPS),
            "sold": flt(sale.get("qty")),
            "cover_days": round(free / daily) if daily > 0 and free > 0 else None,
        }
    return {"rows": rows, "parents": parents}


def _in_group(name, group, parents):
    seen = set()
    parent = parents.get(name)
    while parent and parent not in seen:
        if parent == group:
            return True
        seen.add(parent)
        parent = parents.get(parent)
    return False


@frappe.whitelist()
def get_rows(params=None):
    """Rows of the catalog and their totals: {"rows": [...], "totals": {...}}.

    The figures of all the items come from a shared copy of a minute (core/catalog_cache.py); «Оновити» rebuilds it.
    """
    from beeone_app.core.catalog_cache import cached

    _check_read()
    params = _parse(params, {})
    date = getdate(params.get("date") or today())
    warehouse = params.get("warehouse") or None
    price = params.get("price") or PRICE_LAST_SALE
    flags = {f for f in (params.get("flags") or []) if f in FLAGS}
    base = cached("items", [str(date), warehouse, price], lambda: _base_rows(date, warehouse, price), refresh=bool(params.get("refresh")))
    group = params.get("group")
    found = picker.search_items((params.get("search") or "")[:SEARCH_LENGTH])
    rows = [
        row
        for row in base["rows"].values()
        if (params.get("show_disabled") or not row["disabled"])
        and (found is None or row["name"] in found)
        and (not group or _in_group(row["name"], group, base["parents"]))
        and _passes(row, flags)
    ]
    sort = params.get("sort") if params.get("sort") in SORTS else "title"
    rows.sort(key=_sort_key(sort), reverse=bool(params.get("desc")))
    totals = {
        f: sum(flt(x[f]) for x in rows)
        for f in ("free", "reserve", "total", "expected", "acc_amount", "sold")
    }
    totals["count"] = len(rows)
    totals["ledger_diff"] = sum(1 for x in rows if x["ledger_diff"])
    return {"rows": rows, "totals": totals, "rights": rights()}


# ---------------------------------------------------------------- card


def _titles(doctype, names, field):
    names = [n for n in set(names) if n]
    if not names:
        return {}
    return dict(frappe.get_all(doctype, filters={"name": ["in", names]}, fields=["name", field], as_list=True))


def _images(item):
    files = frappe.get_all(
        "File",
        filters={"attached_to_doctype": "Item", "attached_to_name": item.name, "is_folder": 0},
        fields=["file_url"],
        order_by="creation",
    )
    urls = [item.image] if item.image else []
    for f in files:
        url = f.file_url or ""
        if url not in urls and url.lower().rsplit(".", 1)[-1] in ("png", "jpg", "jpeg", "webp", "gif", "svg"):
            urls.append(url)
    return urls


def _reserve_orders(item, date, warehouse=None):
    filters = {"customer_order": ["is", "set"]}
    if warehouse:
        filters["warehouse"] = warehouse
    by_order = _sum_by(RESERVE_REGISTER, [item], ["customer_order", "warehouse"], filters, date)
    orders = {}
    for (order, _wh), qty in by_order.items():
        orders[order] = orders.get(order, 0.0) + qty
    orders = {k: v for k, v in orders.items() if v > QTY_EPS}
    if not orders:
        return []
    docs = frappe.get_all(
        "Customer Order",
        filters={"name": ["in", list(orders)]},
        fields=["name", "counterparty", "posting_date", "shipment_date"],
    )
    names = _titles("Counterparty", [d.counterparty for d in docs], "counterparty_name")
    out = [
        {
            "order": d.name,
            "counterparty": names.get(d.counterparty) or d.counterparty,
            "date": d.shipment_date or d.posting_date,
            "qty": orders[d.name],
        }
        for d in docs
    ]
    return sorted(out, key=lambda x: str(x["date"] or ""))


def _expected_orders(item, date):
    rows = _read(
        EXPECTED_REGISTER,
        filters={"item": item, "posting_date": ["<=", date]},
        fields=["supplier_order", {"SUM": "qty", "as": "qty"}, {"MAX": "expected_date", "as": "expected_date"}],
        group_by="supplier_order",
        order_by="",
        limit_page_length=0,
    )
    return sorted(
        ({"order": r.supplier_order, "qty": flt(r.qty), "date": r.expected_date} for r in rows if flt(r.qty) > QTY_EPS),
        key=lambda x: str(x["date"] or ""),
    )


@frappe.whitelist()
def get_card(item, params=None):
    """Everything about one item for the side panel."""
    _check_read()
    doc = frappe.get_doc("Item", item)
    doc.check_permission("read")
    params = _parse(params, {})
    date = getdate(params.get("date") or today())
    warehouse = params.get("warehouse") or None
    r = rights()

    by_wh = stock([item], date, warehouse, by_warehouse=True) if r["stock"] else {}
    titles = _titles("Business Unit", [k[1] for k in by_wh], "title")
    warehouses = sorted(
        (
            {"warehouse": k[1], "title": titles.get(k[1]) or k[1], "total": v["total"], "reserve": v["reserve"], "free": v["total"] - v["reserve"]}
            for k, v in by_wh.items()
            if abs(v["total"]) > QTY_EPS or abs(v["reserve"]) > QTY_EPS
        ),
        key=lambda x: -x["total"],
    )
    total = stock([item], date, warehouse).get((item,), {}) if r["stock"] else {}

    price_rows = []
    for p in frappe.get_all("Price Type", filters={"disabled": 0}, fields=["name", "title", "for_purchase"], order_by="title"):
        if p.for_purchase and not r["purchase"]:
            continue
        value = type_prices([item], p.name, date).get(item)
        if value is not None:
            price_rows.append({"label": p.title, "value": value})
    last_sale = _last_prices(SALES_REGISTER, [item], date).get(item)
    if last_sale:
        price_rows.append({"label": "Остання ціна продажу", "value": last_sale[0], "date": last_sale[1]})
    if r["purchase"]:
        last_purchase = _last_prices(PURCHASES_REGISTER, [item], date).get(item)
        if last_purchase:
            price_rows.append({"label": "Остання ціна закупівлі", "value": last_purchase[0], "date": last_purchase[1]})

    accounting = []
    acc_total = None
    if r["ledger"]:
        by_acc = ledger([item], date, warehouse, by_account=True)
        accounting = [
            {"account": acc, "qty": v["qty"], "amount": v["amount"]}
            for (_i, acc), v in sorted(by_acc.items(), key=lambda kv: kv[0][1])
            if abs(v["qty"]) > QTY_EPS or abs(v["amount"]) > 0.005
        ]
        acc_total = {"qty": sum(a["qty"] for a in accounting), "amount": sum(a["amount"] for a in accounting)}
    cost = _unit_cost(acc_total) if r["cost"] else None

    sale = sold([item], date, warehouse).get(item, {}) if frappe.has_permission(SALES_REGISTER, "read") else {}
    free = flt(total.get("total")) - flt(total.get("reserve"))
    daily = flt(sale.get("qty")) / SALES_DAYS
    barcodes = frappe.get_all("Item Barcode", filters={"item": item}, pluck="barcode", limit=3)
    return {
        "name": doc.name,
        "title": doc.item_name,
        "full_name": doc.full_name if doc.full_name and doc.full_name != doc.item_name else None,
        "code": doc.item_code,
        "sku": doc.sku,
        "uom": doc.stock_uom,
        "barcodes": barcodes,
        "group": frappe.db.get_value("Item", doc.parent_item, "item_name") if doc.parent_item else None,
        "category": doc.category,
        "description": doc.description,
        "disabled": doc.disabled,
        "min_stock": flt(doc.min_stock),
        "images": _images(doc),
        "stock": {
            "total": flt(total.get("total")),
            "reserve": flt(total.get("reserve")),
            "expected": flt(total.get("expected")),
            "free": free,
        },
        "warehouses": warehouses,
        "reserves": _reserve_orders(item, date, warehouse) if r["stock"] else [],
        "expected": _expected_orders(item, date) if r["stock"] else [],
        "prices": price_rows,
        "cost": cost,
        "accounting": accounting,
        "accounting_total": acc_total,
        "sold": {"qty": flt(sale.get("qty")), "amount": flt(sale.get("amount")), "days": SALES_DAYS},
        "cover_days": round(free / daily) if daily > 0 and free > 0 else None,
        "rights": r,
    }


@frappe.whitelist()
def set_image(item, file_url):
    """The main picture of the item (an uploaded file of the item)."""
    doc = frappe.get_doc("Item", item)
    doc.check_permission("write")
    doc.image = file_url
    doc.save()
    return doc.image


# ---------------------------------------------------------------- the form of the item

MOVEMENTS = 15
MONTHS = 12
TOP_DAYS = 90


def _movements(item, limit=MOVEMENTS):
    rows = _read(
        BALANCE_REGISTER,
        filters={"item": item},
        fields=["posting_date", "registrar_type", "registrar", "warehouse", "qty"],
        order_by="posting_date desc, posting_time desc, creation desc",
        limit_page_length=limit,
    )
    titles = _titles("Business Unit", [r.warehouse for r in rows], "title")
    return [
        {
            "date": r.posting_date,
            "doctype": r.registrar_type,
            "name": r.registrar,
            "warehouse": titles.get(r.warehouse) or r.warehouse,
            "qty": flt(r.qty),
        }
        for r in rows
    ]


def _monthly_sales(item, date, months=MONTHS):
    """[{"month": "2026-01", "qty", "amount"}] of the last months, the current one last; empty months too."""
    first = getdate(date).replace(day=1)
    keys = []
    y, m = first.year, first.month
    for _i in range(months):
        keys.append(f"{y:04d}-{m:02d}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    keys.reverse()
    start = getdate(keys[0] + "-01")
    rows = _read(
        SALES_REGISTER,
        filters={"item": item, "posting_date": ["between", [start, date]]},
        fields=["posting_date", "qty", "amount"],
        order_by="",
        limit_page_length=0,
    )
    out = {k: {"month": k, "qty": 0.0, "amount": 0.0} for k in keys}
    for r in rows:
        k = str(r.posting_date)[:7]
        if k in out:
            out[k]["qty"] += flt(r.qty)
            out[k]["amount"] += flt(r.amount)
    return list(out.values())


def _top_customers(item, date, days=TOP_DAYS, limit=5):
    rows = _read(
        SALES_REGISTER,
        filters={"item": item, "posting_date": ["between", [add_days(date, -days + 1), date]], "counterparty": ["is", "set"]},
        fields=["counterparty", {"SUM": "qty", "as": "qty"}, {"SUM": "amount", "as": "amount"}],
        group_by="counterparty",
        order_by="",
        limit_page_length=0,
    )
    rows = sorted((r for r in rows if flt(r.qty) > QTY_EPS), key=lambda r: -flt(r.amount))[:limit]
    names = _titles("Counterparty", [r.counterparty for r in rows], "counterparty_name")
    return [{"counterparty": r.counterparty, "title": names.get(r.counterparty) or r.counterparty, "qty": flt(r.qty), "amount": flt(r.amount)} for r in rows]


def _last_purchases(item, limit=5):
    rows = _read(
        PURCHASES_REGISTER,
        filters={"item": item, "qty": [">", 0]},
        fields=["posting_date", "counterparty", "registrar_type", "registrar", "qty", "amount"],
        order_by="posting_date desc, posting_time desc, creation desc",
        limit_page_length=limit,
    )
    names = _titles("Counterparty", [r.counterparty for r in rows], "counterparty_name")
    return [
        {
            "date": r.posting_date,
            "counterparty": names.get(r.counterparty) or r.counterparty,
            "doctype": r.registrar_type,
            "name": r.registrar,
            "qty": flt(r.qty),
            "price": flt(r.amount) / flt(r.qty) if flt(r.qty) else None,
        }
        for r in rows
    ]


def _group_path(parent):
    path, seen = [], set()
    while parent and parent not in seen:
        seen.add(parent)
        row = frappe.db.get_value("Item", parent, ["item_name", "parent_item"], as_dict=True)
        if not row:
            break
        path.insert(0, {"name": parent, "title": row.item_name or parent})
        parent = row.parent_item
    return path


@frappe.whitelist()
def get_overview(item):
    """The card of the catalog and the history for the form of the item: movements, monthly sales, customers, purchases."""
    card = get_card(item)
    date = getdate(today())
    can_sales = frappe.has_permission(SALES_REGISTER, "read")
    card["group_path"] = _group_path(frappe.db.get_value("Item", item, "parent_item"))
    card["movements"] = _movements(item) if card["rights"]["stock"] else []
    card["monthly"] = _monthly_sales(item, date) if can_sales else []
    card["customers"] = _top_customers(item, date) if can_sales else []
    card["purchases"] = _last_purchases(item) if card["rights"]["purchase"] and frappe.has_permission(PURCHASES_REGISTER, "read") else []
    card["top_days"] = TOP_DAYS
    return card
