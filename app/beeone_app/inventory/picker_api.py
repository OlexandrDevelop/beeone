# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Підбір товарів» (user 2026-11-24: very fast, very convenient and clear; the mock-up approved): one window with the
groups of the items, one search line (name, code, article, barcode, scanner), and in one row — the free management
balance of the warehouse, the accounting balance of the organization, the reserve, the expected receipt, the last
purchase price, the price of the document's price type with its markup, the profitability; the details of a row;
the basket; the transfer into the document in one call (inventory.picker.transfer).

Speed: the rows of a group or a search are counted with one query per figure for all the items at once (no query per
item), at most `LIMIT` rows; the groups come once with the context.
"""

import json

import frappe
from frappe.utils import flt, getdate, nowdate

from beeone_app.inventory import picker as base
from beeone_app.inventory.platform import PURCHASE_PRICE_RIGHT
from beeone_app.pricing import engine

LIMIT = 300
STOCK_ACCOUNTS = ("20%", "22%", "26%", "28%")


def _json(value, default):
    if value in (None, ""):
        return default
    return json.loads(value) if isinstance(value, str) else value


def _caller(caller_doctype):
    from beeone_app.inventory.page.item_picker.item_picker import _check_caller

    _check_caller(caller_doctype)


@frappe.whitelist()
def context(caller_doctype, doc=None):
    """The document's parameters (inventory.picker.init_params) and the groups of the items: the tree with the number
    of items right in every group."""
    _caller(caller_doctype)
    doc = frappe._dict(_json(doc, {}))
    params = base.init_params(caller_doctype, doc)
    params["date"] = str(params["date"])[:10]
    params["organization"] = doc.get("organization")
    params["counterparty"] = doc.get("counterparty") or doc.get("supplier")
    groups = frappe.db.sql(
        """select g.name, g.item_name as title, g.parent_item as parent,
                  (select count(*) from `tabItem` i where i.parent_item = g.name and i.is_group = 0
                     and coalesce(i.disabled, 0) = 0) as items
           from `tabItem` g where g.is_group = 1 and coalesce(g.disabled, 0) = 0 order by g.item_name""",
        as_dict=True,
    )
    markups = {}
    for r in frappe.get_all("Price Type Group Markup", filters={"parenttype": "Price Type"}, fields=["parent", "item", "markup_percent"]):
        markups.setdefault(r.parent, {})[r.item] = flt(r.markup_percent)
    return {
        "params": params,
        "markups": markups,
        "price_types": frappe.get_all("Price Type", filters={"disabled": 0}, fields=["name", "title"], order_by="title"),
        "show_purchase": _purchase_visible(),
        "groups": groups,
    }


def _purchase_visible():
    roles = set(frappe.get_roles())
    return "Administrator" in roles or PURCHASE_PRICE_RIGHT in roles or "System Manager" in roles


FIELDS = ["name", "item_code", "item_name", "sku", "stock_uom", "vat_rate"]


def _find(p):
    """The items of the search (every word in the code / name / article, or a barcode) inside the group (with its
    subgroups); only the item types the document takes; at most LIMIT."""
    filters = {"is_group": 0, "disabled": 0, "item_type": ["in", list(base.allowed_item_types(p.caller_doctype))]}
    names = base.item_names_in_group(p.item_group)
    found = base.search_items(p.search)
    if found is not None:
        names = [n for n in found if names is None or n in set(names)]
    if names is not None:
        if not names:
            return []
        filters["name"] = ["in", list(names)]
    return frappe.get_all("Item", filters=filters, fields=FIELDS, order_by="item_name, name", limit_page_length=LIMIT)


def _sums(sql, values):
    return {r[0]: flt(r[1]) for r in frappe.db.sql(sql, values)}


def _figures(p, found):
    """{figure: {item: value}} for all the found items at once: one query per figure."""
    items = [r.name for r in found]
    date = getdate(p.date or nowdate())
    v = {"items": tuple(items), "date": date, "warehouse": p.warehouse or "", "organization": p.organization or ""}
    wh = " and warehouse = %(warehouse)s" if p.warehouse else ""
    org = " and organization = %(organization)s" if p.organization else ""
    out = {
        "stock": _sums(f"""select item, sum(qty) from `tabStock In Warehouses` where item in %(items)s
                           and posting_date <= %(date)s{wh} group by item""", v),
        "reserve": _sums(f"""select item, sum(qty) from `tabStock` where item in %(items)s and posting_date <= %(date)s{wh}
                             and coalesce(customer_order, '') != '' group by item""", v),
        "ledger": _sums(
            f"""select item, sum(q) from (
                  select subconto_dr_1 as item, qty_dr as q from `tabLedger Entry` where subconto_dr_kind_1 = 'item'
                    and subconto_dr_1 in %(items)s and posting_date <= %(date)s and account_dr like '2%%'{org}
                  union all
                  select subconto_cr_1, -qty_cr from `tabLedger Entry` where subconto_cr_kind_1 = 'item'
                    and subconto_cr_1 in %(items)s and posting_date <= %(date)s and account_cr like '2%%'{org}
                ) x group by item""", v),
        # per order: a receipt above its order (or of an order not loaded from 1С) does not make the others negative
        "expected": _sums("""select item, sum(greatest(q, 0)) from (select item, supplier_order, sum(qty) as q
                               from `tabSupplier Orders Register` where item in %(items)s and posting_date <= %(date)s
                               group by item, supplier_order) x group by item""", v),
        "cost": {r[0]: flt(r[1]) / flt(r[2]) for r in frappe.db.sql(
            """select item, sum(amount), sum(qty) from `tabStock` where item in %(items)s and posting_date <= %(date)s
               group by item having sum(qty) > 0""", v)},
        "bought": {},
    }
    if p.counterparty:
        v["counterparty"] = p.counterparty
        out["bought"] = _sums("""select item, count(*) from `tabSales Register` where item in %(items)s
                                 and counterparty = %(counterparty)s group by item""", v)
    out["buy"] = {k: flt(x[0]) for k, x in engine.last_purchase(items, date).items()} if _purchase_visible() else {}
    out["price"], out["markup"] = _prices(p.price_type, found, date)
    return out


def _vat_rates(found):
    codes = {r.vat_rate for r in found if r.vat_rate}
    rates = dict(frappe.get_all("VAT Rate", filters={"name": ["in", list(codes)]}, fields=["name", "rate"], as_list=True)) if codes else {}
    return {r.name: flt(rates.get(r.vat_rate)) for r in found if r.vat_rate}


def _prices(price_type, found, date):
    """({item: price}, {item: markup %}) of the price type: a last-purchase type in a batch, else the register price."""
    if not price_type:
        return {}, {}
    s = engine.settings(price_type)
    if not s:
        return {}, {}
    rates = _vat_rates(found)
    if s.is_dynamic and s.base_source == "last_purchase":
        prices = engine.prices(price_type, [r.name for r in found], date, rates)
    else:
        from beeone_app.sales.doctype.customer_order.pricing import _register_price

        prices = {r.name: _register_price(price_type, r.name, None, str(date), vat_rate=rates.get(r.name)) for r in found}
    markups = {r.name: flt(engine.markup(price_type, r.name, s.markup_percent)) for r in found} if s.is_dynamic else {}
    return {k: flt(x) for k, x in prices.items() if x is not None}, markups


@frappe.whitelist()
def rows(params=None):
    """The rows of the picker: the group or the search, with every figure counted for all the rows at once."""
    p = frappe._dict(_json(params, {}))
    _caller(p.caller_doctype)
    if p.remember:
        base.remember_group(p.item_group)
    found = _find(p)
    if not found:
        return {"rows": [], "limited": False}
    f = _figures(p, found)
    reservation = base._enabled("use_reservation")
    out = []
    for r in found:
        reserve = flt(f["reserve"].get(r.name)) if reservation else 0
        out.append({
            "item": r.name, "code": r.item_code, "sku": r.sku, "name": r.item_name, "uom": r.stock_uom,
            "free": flt(f["stock"].get(r.name)) - reserve, "ledger": flt(f["ledger"].get(r.name)), "reserve": reserve,
            "expected": flt(f["expected"].get(r.name)), "buy": f["buy"].get(r.name), "price": f["price"].get(r.name),
            "markup": f["markup"].get(r.name), "cost": flt(f["cost"].get(r.name)), "bought": bool(f["bought"].get(r.name)),
        })
    kind = p.filter or "all"
    if kind == "stock":
        out = [r for r in out if r["free"] > 0]
    elif kind == "ledger":
        out = [r for r in out if r["ledger"] > 0]
    elif kind == "buyer":
        out = [r for r in out if r["bought"]]
    return {"rows": out, "limited": len(found) >= LIMIT}


@frappe.whitelist()
def detail(item, params=None):
    """The details of a row: the balances by warehouses, the prices of all the sale price types, the last purchases,
    the last sales to the counterparty of the document."""
    p = frappe._dict(_json(params, {}))
    _caller(p.caller_doctype)
    date = getdate(p.date or nowdate())
    warehouses = frappe.db.sql(
        """select w.warehouse, coalesce(b.title, w.warehouse), sum(w.qty) from `tabStock In Warehouses` w
           left join `tabBusiness Unit` b on b.name = w.warehouse
           where w.item = %s and w.posting_date <= %s group by w.warehouse, b.title having sum(w.qty) != 0""",
        (item, date),
    )
    from beeone_app.sales.doctype.customer_order.pricing import _register_price

    rate = flt(frappe.db.get_value("VAT Rate", frappe.db.get_value("Item", item, "vat_rate"), "rate"))
    types = []
    for t in frappe.get_all("Price Type", filters={"disabled": 0}, fields=["name", "title"], order_by="title"):
        s = engine.settings(t.name)
        price = _register_price(t.name, item, None, str(date), vat_rate=rate)
        types.append({"title": t.title, "price": flt(price) if price is not None else None,
                      "markup": flt(engine.markup(t.name, item, s.markup_percent)) if s and s.is_dynamic else None})
    purchases = frappe.db.sql(
        """select p.period, coalesce(c.counterparty_name, p.counterparty), p.price / coalesce(nullif(p.conversion_factor, 0), 1)
           from `tabCounterparty Item Price` p left join `tabCounterparty` c on c.name = p.counterparty
           where p.item = %s order by p.period desc, p.creation desc limit 4""",
        (item,),
    ) if _purchase_visible() else []
    sales = []
    if p.counterparty:
        sales = frappe.db.sql(
            """select posting_date, sum(qty), sum(amount + coalesce(vat_amount, 0)) from `tabSales Register`
               where item = %s and counterparty = %s group by posting_date, sales_document
               order by posting_date desc limit 4""",
            (item, p.counterparty),
        )
    return {
        "warehouses": [{"title": w[1], "qty": flt(w[2])} for w in warehouses],
        "prices": types,
        "purchases": [{"date": str(x[0])[:10], "supplier": x[1], "price": flt(x[2])} for x in purchases],
        "sales": [{"date": str(x[0])[:10], "qty": flt(x[1]), "price": flt(x[2]) / flt(x[1]) if flt(x[1]) else 0} for x in sales],
    }


@frappe.whitelist()
def transfer(caller_doctype, doc=None, selected=None, params=None):
    """The basket into the table «Запаси» of the document in one call (the «При зміні» of every row, the totals)."""
    from beeone_app.inventory.page.item_picker.item_picker import transfer_to_document

    return transfer_to_document(caller_doctype, doc, selected, params)
