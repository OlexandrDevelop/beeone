# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Stock Reservation: behaviour of the header — creation, organization, warehouse, date (SKL-054)
and of the «Запаси» rows — free and reserved balance А22, quantity limit, unit, transfer А23.

Source: docs/склад/резервування-запасів.md (Поведінка полів › Шапка, ТЧ «Запаси»), алгоритми А22, А23.
The checks are SKL-055, the posting is SKL-056.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_create
from beeone_app.inventory.doctype.stock_reservation import stock_reservation as balances
from beeone_app.sales.doctype.customer_order import pricing

DOCTYPE = "Stock Reservation"
TABLE = "inventory"
STOCK_ITEM_TYPES = balances.STOCK_ITEM_TYPES

CONFIRM_ORGANIZATION = "Замовлення іншої організації буде очищено. Продовжити?"
ORDER_FIELDS = ("order_from", "order_to")


def _rows(doc):
    return list(doc.get(TABLE) or [])


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _user_organization():
    from beeone_app.company.settings import get_setting

    return _user_default("organization") or get_setting("default_organization")


def _main_warehouse():
    from beeone_app.company.settings import get_setting

    return _user_default("warehouse") or get_setting("default_warehouse")


def _current_employee():
    return frappe.db.get_value("Employee", {"user": frappe.session.user, "state": ["!=", "dismissed"]}, "name")


def _num(row, field, default=0.0):
    return float(pricing._get(row, field, default) or default)


# ---------------------------------------------------------------- creation


@on_create(DOCTYPE)
def on_create_stock_reservation(doc):
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.organization = _user_organization()
    doc.warehouse = _main_warehouse()
    doc.responsible = _current_employee()
    doc.owner = frappe.session.user


# ---------------------------------------------------------------- rows: А22, А23


def read_balances(doc, row):
    """А22: `free_qty` and `reserved_qty` of the row in the unit of the row."""
    factor = balances._factor(row)
    pricing._set(row, "free_qty", balances.free_qty_base(doc, row) / factor)
    pricing._set(row, "reserved_qty", balances.reserved_qty_base(doc, row) / factor)


def source_qty(doc, row):
    """Balance of the source of the row in the unit of the row; never below 0."""
    return max(balances.source_qty_base(doc, row) / balances._factor(row), 0.0)


def limit_qty(doc, row):
    """`qty = min(qty, available)`."""
    if not pricing._get(row, "item"):
        return
    available = source_qty(doc, row)
    if _num(row, "qty") > available:
        pricing._set(row, "qty", available)


def take_all(doc, row):
    """The command «Усе»: `qty` is the whole balance of the source in the unit of the row."""
    read_balances(doc, row)
    pricing._set(row, "qty", source_qty(doc, row))


def _warn_item_not_in_order(row, field):
    order, item = pricing._get(row, field), pricing._get(row, "item")
    if not order or not item:
        return
    if not frappe.db.exists("Customer Order Inventory", {"parent": order, "parentfield": "inventory", "item": item}):
        name = frappe.db.get_value("Item", item, "item_name") or item
        frappe.msgprint(f"Замовлення «{order}» не містить номенклатури «{name}»", indicator="orange")


def _recalculate_row(doc, row):
    read_balances(doc, row)
    limit_qty(doc, row)


@on_change(DOCTYPE, "inventory.item")
def on_change_item(doc, row=None):
    if row is None:
        return
    item = pricing._get(row, "item")
    if not item:
        return
    for field in ("item_variant", "batch"):
        pricing._set(row, field, None)
    from beeone_app.products.platform import get_document_uom
    doc_uom = get_document_uom(item)
    pricing._set(row, "uom_doctype", doc_uom["uom_doctype"])
    pricing._set(row, "uom", doc_uom["uom"])
    pricing._set(row, "conversion_factor", doc_uom["conversion_factor"])
    pricing._set(row, "qty", 1)
    for field in ORDER_FIELDS:
        _warn_item_not_in_order(row, field)
    read_balances(doc, row)


@on_change(DOCTYPE, "inventory.item_variant")
def on_change_item_variant(doc, row=None):
    if row is not None:
        read_balances(doc, row)


@on_change(DOCTYPE, "inventory.batch")
def on_change_batch(doc, row=None):
    if row is not None:
        read_balances(doc, row)


@on_change(DOCTYPE, "inventory.order_from")
def on_change_order_from(doc, row=None):
    if row is not None:
        _recalculate_row(doc, row)


@on_change(DOCTYPE, "inventory.order_to")
def on_change_order_to(doc, row=None):
    if row is not None:
        _warn_item_not_in_order(row, "order_to")
        _recalculate_row(doc, row)


@on_change(DOCTYPE, "inventory.production_order_from")
def on_change_production_order_from(doc, row=None):
    if row is not None:
        _recalculate_row(doc, row)


@on_change(DOCTYPE, "inventory.production_order_to")
def on_change_production_order_to(doc, row=None):
    if row is not None:
        _recalculate_row(doc, row)


@on_change(DOCTYPE, "inventory.uom")
def on_change_uom(doc, row=None):
    if row is None:
        return
    pricing._set(row, "conversion_factor", balances.unit_factor(row))
    _recalculate_row(doc, row)


@on_change(DOCTYPE, "inventory.qty")
def on_change_qty(doc, row=None):
    if row is not None:
        limit_qty(doc, row)


# ---------------------------------------------------------------- header on change


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """The orders of the rows that belong to another organization are cleared after a confirmation."""
    foreign = []
    for r in _rows(doc):
        for field in ORDER_FIELDS:
            order = r.get(field)
            if order and frappe.db.get_value("Customer Order", order, "organization") != doc.get("organization"):
                foreign.append((r, field))
    if not foreign:
        return
    confirm(CONFIRM_ORGANIZATION, key="clear_foreign_orders")
    for r, field in foreign:
        r.set(field, None)
        _recalculate_row(doc, r)


@on_change(DOCTYPE, "warehouse")
def on_change_warehouse(doc, row=None):
    """The balances are read on the new warehouse; the rows are marked for a check."""
    for r in _rows(doc):
        read_balances(doc, r)
        if r.get("item"):
            r.set("needs_check", 1)


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    for r in _rows(doc):
        read_balances(doc, r)


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "inventory.item")
def item_choice(doc, row=None):
    return {"is_group": 0, "disabled": 0, "item_type": ["in", list(STOCK_ITEM_TYPES)]}


@choice(DOCTYPE, "warehouse", message="Структурна одиниця „{значення}“ не є складом")
def warehouse_choice(doc, row=None):
    return {"unit_type": ["in", list(balances.WAREHOUSE_TYPES)], "deletion_mark": 0}


@choice(DOCTYPE, "inventory.batch", message="Партія „{значення}“ не належить номенклатурі або не має залишку")
def batch_choice(doc, row=None):
    if row is None or not pricing._get(row, "item"):
        return {"disabled": 0}
    names = balances.batches_with_balance(doc, row)
    return {"disabled": 0, "item": pricing._get(row, "item"), "name": ["in", names or [""]]}


@choice(DOCTYPE, "inventory.order_to", message="Замовлення „{значення}“ закрите або не містить номенклатури")
def order_to_choice(doc, row=None):
    item = pricing._get(row, "item") if row is not None else None
    if not item:
        return {}
    names = balances.customer_orders_with_item(item, doc.get("organization"))
    return {"name": ["in", names or [""]]}


@choice(DOCTYPE, "inventory.order_from", message="Під замовлення „{значення}“ немає резерву цієї позиції")
def order_from_choice(doc, row=None):
    if row is None or not pricing._get(row, "item"):
        return {}
    names = balances.orders_with_reserve(doc, row)
    return {"name": ["in", names or [""]]}


@choice(DOCTYPE, "inventory.uom")
def uom_choice(doc, row=None):
    item = pricing._get(row, "item") if row is not None else None
    if not item:
        return {"name": ["in", [""]]}
    return {"item": item}


def picking(doc):
    """Picking (`pick`): free and reserved balance of the warehouse for every item that has stock there."""
    warehouse = doc.get("warehouse")
    if not warehouse:
        return []
    rows = frappe.db.sql(
        "select item, item_variant, batch, "
        "sum(case when coalesce(customer_order, '') = '' and coalesce(production_order, '') = '' then qty else 0 end), "
        "sum(case when coalesce(customer_order, '') <> '' or coalesce(production_order, '') <> '' then qty else 0 end) "
        "from `tabStock` where warehouse = %s group by item, item_variant, batch having sum(qty) > 0",
        (warehouse,),
    )
    return [
        {"item": r[0], "item_variant": r[1] or None, "batch": r[2] or None, "free_qty": float(r[3] or 0), "reserved_qty": float(r[4] or 0)}
        for r in rows
    ]
