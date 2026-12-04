# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Stock Reservation document, «Резервування запасів» (SKL-053): structure, numbering, rights.

Header and row behavior is in stock_reservation_form.py (SKL-054); the checks on save and on posting are here (SKL-055),
the posting is SKL-056 (movements of the register «Stock»). This module also holds the free / reserved balance of А22 used by the form.
Source: docs/склад/резервування-запасів.md («Перевірки при записі і проведенні»).
"""

import frappe
from frappe.beeone.registers import posting

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "РЗ"
TABLE = "inventory"
STOCK_ITEM_TYPES = ("stock", "bundle")
WAREHOUSE_TYPES = ("warehouse", "retail_store")
OPEN_GROUPS = ("open", "in_progress")


class StockReservation(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        check_save(self)

    def before_submit(self):
        ensure_movement_registers()
        check_post(self)

    def make_movements(self):
        return collect_movements(self)

    def check_balances(self):
        # a source balance (free or reserve) must not go negative; on cancel the reserve taken by a shipment is protected
        from beeone_app.inventory.balances import check_stock

        if self.docstatus == 2:
            check_reserve_unused(self)
        check_stock(self, self._collect_movements())

    def before_cancel(self):
        errors = []
        check_period(self, errors)
        _throw(errors)


# ---------------------------------------------------------------- movements of the register «Stock» (SKL-056)

REGISTER = "Stock"


def ensure_movement_registers():
    """Declare the register the document writes (idempotent; the register must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers("Stock Reservation")
    wanted = [REGISTER] + [name for name in current if name != REGISTER]
    if current == wanted or not frappe.db.exists("Register", REGISTER):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements("Stock Reservation", wanted)


def on_doctype_update():
    ensure_movement_registers()


def collect_movements(doc):
    """А23: per row an expense from the source (`order_from` / `production_order_from`, empty = free balance) and a
    receipt into the target (`order_to` / `production_order_to`); `qty × conversion_factor`, the amount is 0."""
    rows = []
    for row in _rows(doc):
        if not row.get("item"):
            continue
        qty = round(float(row.get("qty") or 0) * _factor(row), 6)
        base = {
            "organization": doc.organization,
            "warehouse": doc.warehouse,
            "item": row.item,
            "item_variant": row.get("item_variant") or None,
            "batch": row.get("batch") or None,
            "amount": 0,
        }
        rows.append(
            {
                **base,
                "customer_order": row.get("order_from") or None,
                "production_order": row.get("production_order_from") or None,
                "qty": -qty,
                "direction": "expense",
            }
        )
        rows.append(
            {
                **base,
                "customer_order": row.get("order_to") or None,
                "production_order": row.get("production_order_to") or None,
                "qty": qty,
                "direction": "receipt",
            }
        )
    return {REGISTER: rows}


def check_reserve_unused(doc):
    """Cancel: the reserve received by the document must not be already used (the balance under the order < 0)."""
    for row in _rows(doc):
        order, production = row.get("order_to"), row.get("production_order_to")
        if not row.get("item") or not (order or production):
            continue
        if _register_qty(doc, row, customer_order=order, production_order=production) < -1e-9:
            frappe.throw("Резерв уже використано", frappe.ValidationError)


# ---------------------------------------------------------------- А22: free and reserved balance


def _text(value):
    return value or ""


def _register_qty(doc, row, customer_order=None, production_order=None, reserved_any=False, date=None):
    """Sum of `qty` of the register «Stock» for the position (warehouse, item, variant, batch) of a row, in base units.

    `reserved_any` takes every row with an order; otherwise the orders are matched exactly (empty = free).
    """
    warehouse, item = doc.get("warehouse"), row.get("item")
    if not warehouse or not item:
        return 0.0
    where = ["`warehouse` = %s", "`item` = %s"]
    values = [warehouse, item]
    if doc.get("organization"):
        where.append("`organization` = %s")
        values.append(doc.get("organization"))
    for field in ("item_variant", "batch"):
        where.append(f"coalesce(`{field}`, '') = %s")
        values.append(_text(row.get(field)))
    if reserved_any:
        where.append("(coalesce(`customer_order`, '') <> '' or coalesce(`production_order`, '') <> '')")
    else:
        where.append("coalesce(`customer_order`, '') = %s")
        where.append("coalesce(`production_order`, '') = %s")
        values.extend([_text(customer_order), _text(production_order)])
    if date:
        where.append("`posting_date` <= %s")
        values.append(date)
    result = frappe.db.sql(f"select sum(`qty`) from `tabStock` where {' and '.join(where)}", values)  # noqa: S608
    return float(result[0][0] or 0) if result else 0.0


def _balance_date(doc):
    return str(doc.get("posting_date") or "")[:10] or None


def _factor(row):
    return float(row.get("conversion_factor") or 1) or 1.0


def free_qty_base(doc, row):
    """А22: free balance — the register rows with an empty customer order and an empty production order."""
    return _register_qty(doc, row, date=_balance_date(doc))


def reserved_qty_base(doc, row):
    """А22: reserved under `order_from` / `production_order_from`; the sum of all reserves when both are empty."""
    order, production = row.get("order_from"), row.get("production_order_from")
    date = _balance_date(doc)
    if order or production:
        return _register_qty(doc, row, customer_order=order, production_order=production, date=date)
    return _register_qty(doc, row, reserved_any=True, date=date)


def source_qty_base(doc, row):
    """Balance of the source of the row (А23): the reserve under the source order, the free balance when it is empty."""
    if row.get("order_from") or row.get("production_order_from"):
        return reserved_qty_base(doc, row)
    return free_qty_base(doc, row)


def unit_factor(row):
    """Conversion factor of the unit of the row: «Item UOM» gives its factor, the base unit is 1."""
    if row.get("uom_doctype") == "Item UOM" and row.get("uom"):
        return float(frappe.db.get_value("Item UOM", row.get("uom"), "conversion_factor") or 1) or 1.0
    return 1.0


# ---------------------------------------------------------------- checks on save and on posting (SKL-055)


def _rows(doc):
    return list(doc.get(TABLE) or [])


def _throw(errors):
    if errors:
        frappe.throw("<br>".join(errors), frappe.ValidationError)


def _item_name(item):
    return frappe.db.get_value("Item", item, "item_name") or item


def _number(value):
    number = round(float(value or 0), 3)
    return str(int(number)) if number == int(number) else str(number)


def customer_orders_with_item(item, organization=None, open_only=True):
    """Customer orders (of the organization) that have the item in a row; only of the state groups «Відкрите»/«В роботі»."""
    if not item:
        return []
    orders = set(
        frappe.get_all("Customer Order Inventory", filters={"item": item, "parentfield": "inventory"}, pluck="parent")
    )
    if not orders:
        return []
    filters = {"name": ["in", list(orders)], "docstatus": ["!=", 2]}
    if organization:
        filters["organization"] = organization
    if open_only:
        states = frappe.get_all("Customer Order State", filters={"state_group": ["in", list(OPEN_GROUPS)]}, pluck="name")
        filters["order_state"] = ["in", states or [""]]
    return frappe.get_all("Customer Order", filters=filters, pluck="name")


def orders_with_reserve(doc, row):
    """Customer orders under which the position of the row has a positive reserve on the warehouse."""
    if not doc.get("warehouse") or not row.get("item"):
        return []
    where = ["warehouse = %s", "item = %s", "coalesce(customer_order, '') <> ''"]
    values = [doc.get("warehouse"), row.get("item")]
    if doc.get("organization"):
        where.append("organization = %s")
        values.append(doc.get("organization"))
    for field in ("item_variant", "batch"):
        if row.get(field):
            where.append(f"{field} = %s")
            values.append(row.get(field))
    result = frappe.db.sql(
        f"select customer_order from `tabStock` where {' and '.join(where)} group by customer_order having sum(qty) > 0",  # noqa: S608
        values,
    )
    return [r[0] for r in result]


def batches_with_balance(doc, row):
    """Batches of the item with a positive balance (free or reserved) on the warehouse."""
    if not doc.get("warehouse") or not row.get("item"):
        return []
    where = ["warehouse = %s", "item = %s", "coalesce(batch, '') <> ''"]
    values = [doc.get("warehouse"), row.get("item")]
    if doc.get("organization"):
        where.append("organization = %s")
        values.append(doc.get("organization"))
    result = frappe.db.sql(
        f"select batch from `tabStock` where {' and '.join(where)} group by batch having sum(qty) > 0",  # noqa: S608
        values,
    )
    return [r[0] for r in result]


def _check_header(doc, errors):
    for field, label in (("organization", "Організація"), ("warehouse", "Склад")):
        if not doc.get(field):
            frappe.throw(f"Не заповнено поле „{label}“", frappe.MandatoryError)
    unit_type, title = frappe.db.get_value("Business Unit", doc.warehouse, ["unit_type", "title"]) or (None, None)
    if unit_type not in WAREHOUSE_TYPES:
        errors.append(f"Структурна одиниця „{title or doc.warehouse}“ не є складом")


def _check_order_to(doc, row, no, item_name, errors):
    order = row.get("order_to")
    if not order:
        return
    group = None
    state = frappe.db.get_value("Customer Order", order, "order_state")
    if state:
        group = frappe.db.get_value("Customer Order State", state, "state_group")
    if group not in OPEN_GROUPS or frappe.db.get_value("Customer Order", order, "docstatus") == 2:
        errors.append(f"Замовлення „{order}“ закрите або скасоване")
    elif not frappe.db.exists("Customer Order Inventory", {"parent": order, "parentfield": "inventory", "item": row.item}):
        errors.append(f"Замовлення „{order}“ не містить номенклатури „{item_name}“")


def _check_row(doc, row, no, errors):
    if not row.get("item"):
        return
    item = frappe.db.get_value("Item", row.item, ["item_name", "item_type"], as_dict=True)
    if not item:
        return
    if item.item_type not in STOCK_ITEM_TYPES:
        errors.append(f"Номенклатура „{item.item_name}“ (рядок {no}) не є запасом")
    if row.get("batch"):
        batch_item, batch_no = frappe.db.get_value("Item Batch", row.batch, ["item", "batch_no"]) or (None, None)
        if batch_item != row.item:
            errors.append(f"Партія „{batch_no or row.batch}“ не належить номенклатурі „{item.item_name}“ (рядок {no})")
    if row.get("uom_doctype") == "Item UOM" and row.get("uom"):
        values = frappe.db.get_value("Item UOM", row.uom, ["item", "uom", "conversion_factor"], as_dict=True)
        if values:
            if values.item != row.item:
                uom_name = frappe.db.get_value("UOM", values.uom, "uom_name") or values.uom
                errors.append(f"Одиниця „{uom_name}“ не належить номенклатурі „{item.item_name}“ (рядок {no})")
            else:
                row.conversion_factor = values.conversion_factor or 1
    _check_order_to(doc, row, no, item.item_name, errors)


def check_save(doc):
    """Save: required header fields, warehouse type, ownership of the item, batch, unit and order of the rows."""
    errors = []
    _check_header(doc, errors)
    for no, row in enumerate(_rows(doc), 1):
        _check_row(doc, row, no, errors)
    _throw(errors)


def check_period(doc, errors):
    if posting.period_locked(doc):
        errors.append("Дата документа в закритому періоді")


def _source(row):
    return (row.get("order_from") or "", row.get("production_order_from") or "")


def _target(row):
    return (row.get("order_to") or "", row.get("production_order_to") or "")


def _position(row):
    return (row.get("item"), row.get("item_variant") or "", row.get("batch") or "")


def _check_rows(doc, rows, errors):
    for no, row in enumerate(rows, 1):
        if not row.get("item"):
            errors.append(f"У рядку {no} не заповнено номенклатуру")
        if not (row.get("qty") or 0) > 0:
            errors.append(f"У рядку {no} кількість має бути більшою за нуль")
        if _source(row) == _target(row):
            errors.append(f"У рядку {no} джерело і отримувач збігаються")


def _check_sources(doc, rows, errors):
    """The source of every position must cover everything the document takes from it (base units)."""
    needed: dict = {}
    first: dict = {}
    for row in rows:
        if not row.get("item") or _source(row) == _target(row):
            continue
        key = (_position(row), _source(row))
        needed[key] = needed.get(key, 0.0) + float(row.get("qty") or 0) * _factor(row)
        first.setdefault(key, row)
    for key, qty in needed.items():
        row = first[key]
        have = max(source_qty_base(doc, row), 0.0)
        if qty > have + 1e-9:
            errors.append(f"Недостатньо резерву/вільного залишку „{_item_name(row.item)}“: потрібно {_number(qty)}, є {_number(have)}")


def _check_demand(doc, rows, errors):
    """The reserve of the target order of an item must not exceed its unshipped demand."""
    from decimal import Decimal

    from beeone_app.sales.doctype.customer_order import customer_order_orders_movements as order_register

    delta: dict = {}
    for row in rows:
        if not row.get("item") or _source(row) == _target(row):
            continue
        qty = float(row.get("qty") or 0) * _factor(row)
        if row.get("order_to"):
            delta[(row.order_to, row.item)] = delta.get((row.order_to, row.item), 0.0) + qty
        if row.get("order_from"):
            delta[(row.order_from, row.item)] = delta.get((row.order_from, row.item), 0.0) - qty
    targets = {(row.order_to, row.item) for row in rows if row.get("order_to") and row.get("item")}
    for order, item in targets:
        if delta.get((order, item), 0.0) <= 0:
            continue
        order_doc = frappe.get_doc("Customer Order", order)
        demand = sum((q for (i, _v), q in order_register.ordered(order_doc).items() if i == item), Decimal(0))
        demand -= sum((q for (i, _v), q in order_register.shipped(order_doc).items() if i == item), Decimal(0))
        reserved = _order_reserve(order, item)
        if reserved + delta[(order, item)] > float(max(demand, Decimal(0))) + 1e-9:
            errors.append(f"Резерв замовлення „{order}“ перевищить потребу ({_number(demand)})")


def _order_reserve(order, item):
    result = frappe.db.sql(
        "select sum(qty) from `tabStock` where customer_order = %s and item = %s", (order, item)
    )
    return float(result[0][0] or 0) if result else 0.0


def check_post(doc):
    """Posting: a non-empty list, `qty` > 0, source ≠ target, enough source balance, reserve within demand, open period."""
    rows = _rows(doc)
    errors = []
    if not rows:
        errors.append("Не заповнено список „Запаси“")
    else:
        _check_rows(doc, rows, errors)
        if not errors:
            _check_sources(doc, rows, errors)
            _check_demand(doc, rows, errors)
    check_period(doc, errors)
    _throw(errors)


# ---------------------------------------------------------------- create on the basis of a Customer Order (SKL-057)


@frappe.whitelist()
def make_from_customer_order(source_name):
    """Stock Reservation for the shortage of the reserve of a posted Customer Order (free balance → `order_to`)."""
    from beeone_app.company.settings import get_setting, is_enabled
    from beeone_app.sales.doctype.customer_order import customer_order_orders_movements as movements

    if not is_enabled("use_reservation"):
        frappe.throw("Резервування запасів вимкнено")
    order = frappe.get_doc("Customer Order", source_name)
    if order.docstatus != 1:
        frappe.throw(f"Замовлення „{order.name}“ не проведене")
    if movements.state_group(order) in ("canceled", "completed"):
        frappe.throw(f"Замовлення „{order.name}“ у стані „Скасоване“ або „Завершене“: введення на підставі недоступне")

    doc = frappe.new_doc("Stock Reservation")
    doc.organization = order.organization
    doc.warehouse = order.get("reserve_warehouse") or get_setting("default_warehouse")
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    for row in order.get("inventory") or []:
        if not row.get("item") or frappe.db.get_value("Item", row.item, "item_type") not in STOCK_ITEM_TYPES:
            continue
        shortage = round(float(row.get("qty") or 0) - float(row.get("reserve") or 0), 3)
        if shortage <= 0:
            continue
        doc.append(
            TABLE,
            {
                "item": row.item,
                "item_variant": row.get("item_variant"),
                "uom_doctype": row.get("uom_doctype"),
                "uom": row.get("uom"),
                "conversion_factor": row.get("conversion_factor") or 1,
                "qty": shortage,
                "order_to": order.name,
                "order_from": None,
            },
        )
    if not doc.get(TABLE):
        frappe.throw(f"Немає нестачі резерву для замовлення „{order.name}“")
    return doc
