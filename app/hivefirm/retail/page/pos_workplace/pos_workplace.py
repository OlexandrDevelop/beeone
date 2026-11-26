# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Page POS Workplace (ROZ-011): access and initial state of the cashier workplace.

Single source of truth: docs/роздріб/робоче-місце-касира.md.
The page keeps no data of its own: the basket is a draft POS Receipt of the cashier in the open shift
(the rules of the receipt — barcode, prices, discounts, payments — are the ones of pos_receipt_form);
the shift commands and the fiscalization are the services of the module. The cashier mode lets through only
the methods of this module (hivefirm.retail.kiosk), so every command of the screen is here.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt

from hivefirm.company.settings import is_enabled
from hivefirm.retail import shift_service
from hivefirm.retail.doctype.pos_register.pos_register import CASHIER_ROLE, UNCLOSED_STATES, WIDE_ROLES

OPTION = "use_retail"
DEFAULT_KEY = "pos_register"
OPTION_OFF = "Роздрібна торгівля вимкнена"
NOT_A_CASHIER = "Користувач не є касиром жодної каси"
NOT_A_CASHIER_OF = "Користувач не є касиром каси „{0}“"


def _own_registers(user) -> list[str]:
    """Registers (not marked for deletion) where the user is in the «Касири» table."""
    names = frappe.get_all(
        "POS Register Cashier", filters={"user": user, "parenttype": "POS Register"}, pluck="parent", ignore_permissions=True
    )
    if not names:
        return []
    return frappe.get_all(
        "POS Register", filters={"name": ("in", names), "deletion_mark": 0}, pluck="name", order_by="name", ignore_permissions=True
    )


def _choose_register(user, pos_register, own) -> str | None:
    if pos_register:
        if pos_register not in own:
            frappe.throw(_(NOT_A_CASHIER_OF).format(pos_register))
        return pos_register
    last = frappe.defaults.get_user_default(DEFAULT_KEY, user)
    if last in own:
        return last
    return own[0] if len(own) == 1 else None


def _current_shift(pos_register) -> dict | None:
    rows = frappe.get_all(
        "POS Shift",
        filters={"pos_register": pos_register, "shift_state": ("in", UNCLOSED_STATES), "deletion_mark": 0},
        fields=["name", "shift_state", "fiscal_mode"],
        order_by="posting_date desc, posting_time desc, creation desc",
        limit=1,
        ignore_permissions=True,
    )
    return rows[0] if rows else None


def _state(pos_register=None) -> dict:
    """Initial state of the workplace: register, shift, its state, connection and offline receipts."""
    if not is_enabled(OPTION):
        frappe.throw(_(OPTION_OFF))
    user = frappe.session.user
    own = _own_registers(user)
    if not own:
        from hivefirm.retail import kiosk

        # the cashier mode sets its register up by itself (ROZ-302)
        if kiosk.is_pos_only(user):
            own = [kiosk.ensure_register(user)]
        else:
            frappe.throw(_(NOT_A_CASHIER))
    register = _choose_register(user, pos_register, own)
    state = {
        "pos_register": register,
        "shift": None,
        "shift_state": None,
        "online": True,
        "pending_offline_count": 0,
        "shift_age_hours": 0.0,
    }
    shift = _current_shift(register) if register else None
    if not shift:
        return state
    state["shift"] = shift.name
    state["shift_state"] = shift.shift_state
    state["online"] = shift.fiscal_mode != "offline"
    state["shift_age_hours"] = round(shift_service.shift_age_hours(shift.name), 2)
    state["pending_offline_count"] = frappe.db.count("POS Receipt", {"shift": shift.name, "receipt_status": "offline_pending"})
    return state


# ---------------------------------------------------------------- the screen (ROZ-303 … ROZ-305)

RECEIPT = "POS Receipt"
CURRENT_KEY = "pos_current_receipt"
NO_SHIFT = "Спершу відкрийте зміну"
NOT_FOUND = "Не знайдено товар «{0}»"
NOT_OWN = "Це не ваш чек"
EMPTY = "У чеку немає товарів"


@frappe.whitelist()
def get_state(pos_register=None) -> dict:
    """The register, the shift and the current receipt of the cashier."""
    state = _state(pos_register)
    register = state.get("pos_register")
    if register:
        frappe.defaults.set_user_default(DEFAULT_KEY, register)
        state["register_title"] = frappe.db.get_value("POS Register", register, "title") or register
    state["cashier"] = frappe.utils.get_fullname(frappe.session.user)
    if state.get("shift"):
        posting = frappe.db.get_value("POS Shift", state["shift"], ["posting_date", "posting_time"], as_dict=True)
        state["shift_opened_at"] = f"{frappe.utils.formatdate(posting.posting_date)} {str(posting.posting_time)[:5]}"
        state["can_close_shift"] = bool(
            frappe.db.get_value("POS Register Cashier", {"parent": register, "user": frappe.session.user}, "can_close_shift")
            or "Керівник" in frappe.get_roles()
        )
        state["receipt"] = _view(_current(state["shift"]))
        state["postponed"] = _postponed(state["shift"], state["receipt"] and state["receipt"]["name"])
    return state


def _open_shift_of(register):
    state = _state(register)
    if not state.get("shift") or state.get("shift_state") != "open":
        frappe.throw(_(NO_SHIFT))
    return state


def _current(shift):
    """The draft receipt the cashier works on in the shift, or None."""
    name = frappe.defaults.get_user_default(CURRENT_KEY)
    if name and frappe.db.get_value(
        RECEIPT, name, ["shift", "receipt_status", "docstatus"], as_dict=True
    ) == {"shift": shift, "receipt_status": "draft", "docstatus": 0}:
        return frappe.get_doc(RECEIPT, name)
    return None


def _set_current(name):
    frappe.defaults.set_user_default(CURRENT_KEY, name or "")


def _postponed(shift, current=None):
    rows = frappe.get_all(
        RECEIPT,
        filters={"shift": shift, "receipt_status": "draft", "docstatus": 0, "cashier": frappe.session.user, "deletion_mark": 0},
        fields=["name", "document_amount", "posting_time"],
        order_by="creation asc",
    )
    return [
        {"name": r.name, "amount": r.document_amount, "time": str(r.posting_time)[:5]}
        for r in rows
        if r.name != current and frappe.db.count("POS Receipt Item", {"parent": r.name})
    ]


def _new_receipt(register):
    from hivefirm.core.forms import registry

    doc = frappe.new_doc(RECEIPT)
    for fn in registry.get_on_create(RECEIPT):
        fn(doc)
    doc.pos_register = register
    from hivefirm.retail.doctype.pos_receipt.pos_receipt_form import fill_from_register

    fill_from_register(doc)
    return doc


def _view(doc):
    if not doc:
        return None
    rows = []
    for row in doc.get("inventory") or []:
        rows.append(
            {
                "idx": row.idx,
                "item_name": frappe.db.get_value("Item", row.item, "item_name") or row.item,
                "qty": flt(row.qty),
                "uom": row.uom,
                "price": flt(row.price),
                "discount": flt(row.get("discount_amount")),
                "amount": flt(row.get("amount") if row.get("amount") is not None else flt(row.qty) * flt(row.price)),
            }
        )
    return {
        "name": doc.name,
        "rows": rows,
        "total": flt(doc.document_amount),
        "discount": flt(doc.discount_amount),
        "status": doc.receipt_status,
        "provider_message": doc.provider_message,
    }


def _own(name):
    doc = frappe.get_doc(RECEIPT, name)
    if doc.cashier != frappe.session.user and "Керівник" not in frappe.get_roles():
        frappe.throw(_(NOT_OWN))
    return doc


def _save(doc):
    if doc.is_new():
        doc.insert()
    else:
        doc.save()
    _set_current(doc.name)
    return _view(doc)


def _find_items(text, limit=12):
    """Items by an exact code, then by the name or the code containing the text."""
    exact = frappe.get_all("Item", filters={"item_code": text, "disabled": 0}, pluck="name", limit=2)
    if exact:
        return exact
    like = f"%{text}%"
    return frappe.get_all(
        "Item",
        filters={"disabled": 0, "item_type": ["in", ["stock", "service", "bundle"]]},
        or_filters={"item_name": ["like", like], "item_code": ["like", like], "sku": ["like", like]},
        pluck="name",
        order_by="item_name asc",
        limit=limit,
    )


@frappe.whitelist()
def scan(pos_register, code, qty=1):
    """Enter in the scan field: a barcode adds the item (А1 of the receipt); a text finds items by the name or code —
    one item is added at once, several are returned to choose."""
    from hivefirm.retail.doctype.pos_receipt import pos_receipt_form as form

    code = cstr(code).strip()
    if not code:
        return {"receipt": None}
    state = _open_shift_of(pos_register)
    doc = _current(state["shift"]) or _new_receipt(pos_register)
    qty = flt(qty) or 1
    try:
        frappe.db.savepoint("pos_scan")
        form.add_by_barcode(doc, code, qty)
    except frappe.ValidationError:
        frappe.db.rollback(save_point="pos_scan")
        frappe.clear_messages()
        found = _find_items(code)
        if not found:
            frappe.throw(_(NOT_FOUND).format(code))
        if len(found) > 1:
            return {"choose": [_item_choice(name, doc) for name in found]}
        _add_item(doc, found[0], qty)
    return {"receipt": _save(doc)}


def _item_choice(name, doc):
    """A found item with its price of the register and its balance in the warehouse of the register."""
    from frappe.utils import nowdate

    from hivefirm.core.balances import current_balance
    from hivefirm.retail import pricing_adapter

    item = frappe.db.get_value("Item", name, ["name", "item_name", "item_code", "stock_uom", "item_type"], as_dict=True)
    price = pricing_adapter.get_price(doc.price_type, item.name, None, item.stock_uom, nowdate())
    stock = None
    if item.item_type == "stock":
        rows = current_balance("Stock", filters={"warehouse": doc.warehouse, "item": item.name}, resources=["qty"])
        stock = sum(flt(r.get("qty")) for r in rows)
    return {
        "item": item.name, "item_name": item.item_name, "item_code": item.item_code, "uom": item.stock_uom,
        "price": flt(price) if price is not None else None, "stock": stock,
    }


def _add_item(doc, item, qty):
    from hivefirm.retail.doctype.pos_receipt import pos_receipt_form as form

    code = form._main_barcode(item)
    if code:
        try:
            frappe.db.savepoint("pos_add")
            form.add_by_barcode(doc, code, qty)
            return
        except frappe.ValidationError:
            frappe.db.rollback(save_point="pos_add")
    uom = frappe.db.get_value("Item", item, "stock_uom")
    for row in doc.get("inventory") or []:
        # an item without a barcode is added to its row as a scanned one is (А1 of the receipt)
        if (row.item, row.item_variant or None, row.uom) == (item, None, uom) and not form._has_serials(doc, row) and not form.discounts.is_manual(row):
            row.qty = flt(row.qty) + (flt(qty) or 1)
            form._recalc_row_by_percent(row)
            form.recalc_discounts(doc)
            return
    row = doc.append("inventory", {"item": item, "qty": flt(qty) or 1})
    form._fill_row_by_item(doc, row)
    form._recalc_row_and_totals(doc, row)


@frappe.whitelist()
def add_item(pos_register, item, qty=1):
    """An item chosen from the search."""
    state = _open_shift_of(pos_register)
    doc = _current(state["shift"]) or _new_receipt(pos_register)
    _add_item(doc, item, qty)
    return {"receipt": _save(doc)}


def _row(doc, idx):
    for row in doc.get("inventory") or []:
        if cint(row.idx) == cint(idx):
            return row
    frappe.throw(_("Рядок {0} не знайдено").format(idx))


@frappe.whitelist()
def set_qty(receipt, idx, qty):
    from hivefirm.retail.doctype.pos_receipt import pos_receipt_form as form

    doc = _own(receipt)
    row = _row(doc, idx)
    qty = flt(qty)
    if qty <= 0:
        doc.remove(row)
    else:
        row.qty = qty
        form._recalc_row_by_percent(row)
    form.recalc_discounts(doc)
    return {"receipt": _save(doc)}


@frappe.whitelist()
def remove_row(receipt, idx):
    return set_qty(receipt, idx, 0)


@frappe.whitelist()
def postpone(receipt):
    """«Відкласти чек»: the draft stays, the basket is empty for the next customer."""
    _own(receipt)
    _set_current(None)
    return {"ok": True}


@frappe.whitelist()
def resume(receipt):
    """«Поновити відкладений»: the draft comes back to the basket (the current one is postponed)."""
    doc = _own(receipt)
    if doc.receipt_status != "draft":
        frappe.throw(_("Чек уже не чернетка"))
    _set_current(doc.name)
    return {"receipt": _view(doc)}


@frappe.whitelist()
def cancel_receipt(receipt):
    """«Скасувати чек»: a draft becomes «Скасовано»."""
    from hivefirm.retail import receipt_states

    doc = _own(receipt)
    receipt_states.set_status(doc, "cancelled")
    _set_current(None)
    return {"ok": True}


@frappe.whitelist()
def pay(receipt, cash=0, card=0, cash_received=None):
    """«Пробити»: the payments of the receipt, then the fiscalization (А4 of the receipt)."""
    from hivefirm.retail.fiscalization import fiscalize

    doc = _own(receipt)
    if not doc.get("inventory"):
        frappe.throw(_(EMPTY))
    cash, card = flt(cash, 2), flt(card, 2)
    doc.set("payments", [])
    if card:
        doc.append("payments", {"payment_kind": "card", "amount": card})
        if not doc.acquiring_contract:
            doc.acquiring_contract = frappe.db.get_value("POS Register", doc.pos_register, "acquiring_contract")
    if cash:
        doc.append("payments", {"payment_kind": "cash", "amount": cash})
    received = flt(cash_received, 2) if cash_received not in (None, "") else cash
    change = flt(max(0, received - cash), 2) if cash else 0
    doc._payment_edited = True
    doc._cash_received_edited = True
    doc.cash_received, doc.change = received, change
    doc.save()
    result = fiscalize(doc.name)
    # the fiscalization reads the receipt again: the cash handed over and the change are the cashier's
    frappe.db.set_value(RECEIPT, doc.name, {"cash_received": received, "change": change}, update_modified=False)
    doc.reload()
    if doc.receipt_status in ("fiscalized", "offline_pending"):
        _set_current(None)
    return {
        "status": doc.receipt_status,
        "fiscal_code": doc.fiscal_code,
        "change": flt(doc.change),
        "message": result.get("provider_message"),
        "receipt": None if doc.receipt_status in ("fiscalized", "offline_pending") else _view(doc),
    }


@frappe.whitelist()
def open_shift(pos_register):
    from hivefirm.retail import shift_service

    _state(pos_register)
    return shift_service.open_shift(pos_register)


@frappe.whitelist()
def x_report(shift):
    from hivefirm.retail import shift_service

    return shift_service.x_report(shift)


@frappe.whitelist()
def close_shift(shift, counted_cash):
    from hivefirm.retail import shift_service

    _set_current(None)
    return shift_service.close_shift(shift, counted_cash)


@frappe.whitelist()
def expected_cash(shift):
    """The cash the drawer should have now (for «Закрити зміну»): the X-report of the device."""
    from hivefirm.retail import shift_service

    return {"expected_cash": flt(shift_service.x_report(shift).get("expected_cash"))}
