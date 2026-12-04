# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Page POS Workplace (ROZ-011): access and initial state of the cashier workplace.

Single source of truth: docs/роздріб/робоче-місце-касира.md.
The page keeps no data of its own: the basket is a draft POS Receipt of the cashier in the open shift
(the rules of the receipt — barcode, prices, discounts, payments — are the ones of pos_receipt_form);
the shift commands and the fiscalization are the services of the module. The cashier mode lets through only
the methods of this module (beeone_app.retail.kiosk), so every command of the screen is here.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt

from beeone_app.company.settings import is_enabled
from beeone_app.retail import shift_service
from beeone_app.retail.doctype.pos_register.pos_register import (
    UNCLOSED_STATES,
)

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
        from beeone_app.retail import kiosk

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
NOT_FOUND = "Штрихкод {0} не знайдено"
NOT_OWN = "Це не ваш чек"
EMPTY = "У чеку немає товарів"


@frappe.whitelist()
def get_state(pos_register=None) -> dict:
    """The register, the shift and the current receipt of the cashier."""
    from beeone_app.retail.agent import server_version

    state = _state(pos_register)
    state["agent_version"] = server_version()
    register = state.get("pos_register")
    if register:
        frappe.defaults.set_user_default(DEFAULT_KEY, register)
        state["register_title"] = frappe.db.get_value("POS Register", register, "title") or register
        # «Апаратний РРО MG» is fiscalized by the cash program (pos_payment.js)
        device = frappe.db.get_value("POS Register", register, "fiscal_device")
        state["fiscal_provider"] = device and frappe.db.get_value("Fiscal Device Setting", device, "provider")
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


# a receipt being paid stays in the basket until it is fiscalized: «Помилка фіскалізації» is retried with the same
# `receipt_uid`, an MG receipt «Очікує оплати» waits for the result of the cash program
IN_BASKET = ("draft", "awaiting_payment", "fiscal_error")
PAY_FIRST = "Чек уже пробивається: повторіть оплату або скасуйте чек"
MG_SENT = "Чек передано апарату: спершу перевірте останній чек апарата"


def _current(shift):
    """The not posted receipt the cashier works on in the shift, or None."""
    name = frappe.defaults.get_user_default(CURRENT_KEY)
    if not name:
        return None
    row = frappe.db.get_value(RECEIPT, name, ["shift", "receipt_status", "docstatus"], as_dict=True)
    if row and row.shift == shift and row.docstatus == 0 and row.receipt_status in IN_BASKET:
        return frappe.get_doc(RECEIPT, name)
    return None


def _set_current(name):
    frappe.defaults.set_user_default(CURRENT_KEY, name or "")


def _postponed(shift, current=None):
    rows = frappe.get_all(
        RECEIPT,
        filters={"shift": shift, "receipt_status": ["in", IN_BASKET], "docstatus": 0, "cashier": frappe.session.user, "deletion_mark": 0},
        fields=["name", "document_amount", "posting_time"],
        order_by="creation asc",
    )
    return [
        {"name": r.name, "amount": r.document_amount, "time": str(r.posting_time)[:5]}
        for r in rows
        if r.name != current and frappe.db.count("POS Receipt Item", {"parent": r.name})
    ]


def _new_receipt(register):
    from beeone_app.core.forms import registry

    doc = frappe.new_doc(RECEIPT)
    for fn in registry.get_on_create(RECEIPT):
        fn(doc)
    doc.pos_register = register
    from beeone_app.retail.doctype.pos_receipt.pos_receipt_form import fill_from_register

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
                "item": row.item,
                "vat_rate": row.vat_rate,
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
        "client": _view_client(doc),
        "card": doc.discount_card,
    }


def _own(name):
    doc = frappe.get_doc(RECEIPT, name)
    if doc.cashier != frappe.session.user and "Керівник" not in frappe.get_roles():
        frappe.throw(_(NOT_OWN))
    return doc


def _save(doc):
    # the rows of a receipt sent to the fiscal device do not change (the same receipt is retried)
    if doc.receipt_status != "draft":
        frappe.throw(_(PAY_FIRST))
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


def _event(event, doc=None, session_id=None, pos_register=None, duration_ms=None, **data):
    from beeone_app.retail.pos_log import log_event

    log_event(event, session_id=session_id, pos_register=doc.pos_register if doc else pos_register,
              shift=doc.shift if doc else None, document_type=RECEIPT if doc and not doc.is_new() else None,
              document=doc.name if doc and not doc.is_new() else None, duration_ms=duration_ms, data=data)


@frappe.whitelist()
def search(text, pos_register=None, session_id=None):
    state = _open_shift_of(pos_register)
    doc = _current(state["shift"]) or _new_receipt(state["pos_register"])
    text = cstr(text).strip()[:200]
    _event("search.query", doc, session_id, text=text)
    if not text:
        return []
    from beeone_app.company.settings import get_setting

    choices = [_item_choice(name, doc) for name in _find_items(text)]
    return [x for x in choices if x["stock"] is None or x["stock"] > 0 or get_setting("allow_negative_stock")]


@frappe.whitelist()
def scan(pos_register, code, qty=1, session_id=None):
    """Resolve a barcode first; only unresolved human text falls back to search."""
    from beeone_app.retail import barcodes
    from beeone_app.retail.doctype.pos_receipt import pos_receipt_form as form

    code = cstr(code).strip()[:200]
    if not code:
        return {"receipt": None}
    state = _open_shift_of(pos_register)
    doc = _current(state["shift"]) or _new_receipt(pos_register)
    card = frappe.db.get_value("Discount Card", {"card_code": code, "disabled": 0})
    if card:
        result = set_client(pos_register, "card", card, doc.name if not doc.is_new() else None)
        _event("cart.card", doc, session_id, discount_card=card)
        return result
    qty = flt(qty) or 1
    try:
        parsed = barcodes.parse_barcode(code)
    except frappe.ValidationError:
        frappe.clear_messages()
        # A malformed weighted EAN must never become an item-code search.
        found = [] if barcodes.is_weight_barcode(code) else search(code, pos_register, session_id)
        if not found:
            _event("scan.not_found", doc, session_id, code=code)
            frappe.throw(_(NOT_FOUND).format(code))
        if len(found) > 1:
            return {"choose": found}
        _add_item(doc, found[0]["item"], qty)
        item = found[0]["item"]
    else:
        # Do not catch price/stock validation as an unknown barcode.
        row = form.add_by_barcode(doc, code, qty)
        item = parsed["item"]
        if parsed["weighed"]:
            # The receipt references the registered 7-digit template, while the
            # event retains the complete scan and its extracted weight.
            row.barcode = code[:7]
            _event("scan.weighted", doc, session_id, code=code, qty=float(parsed["qty"]))
    result = {"receipt": _save(doc)}
    _event("scan.found", doc, session_id, code=code, item=item)
    _event("cart.add", doc, session_id, item=item, rows=result["receipt"]["rows"])
    return result


def _item_choice(name, doc):
    """A found item with its price of the register and its balance in the warehouse of the register."""
    from frappe.utils import nowdate

    from beeone_app.core.balances import current_balance
    from beeone_app.retail import pricing_adapter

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
    from beeone_app.retail.doctype.pos_receipt import pos_receipt_form as form

    code = form._main_barcode(item)
    if code:
        form.add_by_barcode(doc, code, qty)
        return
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
def add_item(pos_register, item, qty=1, session_id=None):
    """An item chosen from the search."""
    state = _open_shift_of(pos_register)
    doc = _current(state["shift"]) or _new_receipt(pos_register)
    _add_item(doc, item, qty)
    result = {"receipt": _save(doc)}
    _event("search.pick", doc, session_id, item=item)
    _event("cart.add", doc, session_id, item=item, qty=qty)
    return result


def _row(doc, idx):
    for row in doc.get("inventory") or []:
        if cint(row.idx) == cint(idx):
            return row
    frappe.throw(_("Рядок {0} не знайдено").format(idx))


@frappe.whitelist()
def set_qty(receipt, idx, qty, session_id=None):
    from beeone_app.retail.doctype.pos_receipt import pos_receipt_form as form

    doc = _own(receipt)
    row = _row(doc, idx)
    old_qty = flt(row.qty)
    qty = flt(qty)
    if qty <= 0:
        doc.remove(row)
    else:
        row.qty = qty
        form._recalc_row_by_percent(row)
    form.recalc_discounts(doc)
    result = {"receipt": _save(doc)}
    _event("cart.remove" if qty <= 0 else "cart.qty", doc, session_id, idx=idx, old_qty=old_qty, qty=qty)
    return result


@frappe.whitelist()
def remove_row(receipt, idx, session_id=None):
    return set_qty(receipt, idx, 0, session_id)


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
    if doc.docstatus != 0 or doc.receipt_status not in IN_BASKET:
        frappe.throw(_("Чек уже не чернетка"))
    _set_current(doc.name)
    return {"receipt": _view(doc)}


@frappe.whitelist()
def cancel_receipt(receipt, manager_pin=None, session_id=None):
    """«Скасувати чек»: a draft becomes «Скасовано». A receipt with rows is cancelled by a cashier only with the PIN of a
    manager (docs «Рішення: PIN керівника»); a manager cancels it without a PIN, an empty basket needs none."""
    from beeone_app.retail import receipt_states
    from beeone_app.retail.fiscalization import _mg_read

    doc = _own(receipt)
    if doc.receipt_status == "awaiting_payment" and _mg_read(doc, "task"):
        # the task may be printed already: only its result (the last receipt of the device) decides
        frappe.throw(_(MG_SENT))
    manager = None
    may = bool(set(MANAGER_ROLES) & set(frappe.get_roles()))
    if doc.get("inventory") and not may:
        manager = _manager_override(manager_pin, doc.pos_register, doc.shift, session_id, "cancel_receipt")
        if not manager:
            _denied(receipt_states.PIN_REQUIRED, doc.pos_register, doc.shift, session_id)
    receipt_states.set_status(doc, "cancelled", manager_override=may or bool(manager))
    _set_current(None)
    if manager:
        _event("cart.cancel", doc, session_id, manager_override=True, manager=manager)
    return {"ok": True}


CARD_OVER_REST = "Сума карткою {0} перевищує залишок до оплати {1}"
DONE = ("fiscalized", "offline_pending")


def _check_pay_shift(doc):
    """«Пробити» only in the open shift of the receipt (docs «Оплата (діалог)»: зміна відкрита)."""
    if not doc.shift or frappe.db.get_value("POS Shift", doc.shift, "shift_state") != "open":
        frappe.throw(_(NO_SHIFT))


def _paid(doc, result=None):
    """The answer of «Пробити» / of the confirmation: the status, the change, the task for the cash program."""
    result = result or {}
    done = doc.receipt_status in DONE
    if done:
        _set_current(None)
    return {
        "status": doc.receipt_status,
        "fiscal_code": doc.fiscal_code,
        "change": flt(doc.change),
        "message": result.get("provider_message") or doc.provider_message,
        "task": result.get("task"),
        "receipt": None if done else _view(doc),
    }


@frappe.whitelist()
def pay(receipt, cash=0, card=0, cash_received=None, auth_code=None, rrn=None, card_mask=None,
        tax=None, pay_table=None, session_id=None):
    """«Пробити»: the payments of the receipt (cash, card or both), then the fiscalization (А4 of the receipt).

    A cloud provider fiscalizes on the server; «Апаратний РРО MG» gets back the task for the cash program
    (`tax` / `pay_table` are the tables of the device read by the program), its result comes to `confirm_fiscal`.
    A retry of a receipt with «Помилка фіскалізації» sends the same `receipt_uid` (the same MG task).
    """
    from math import ceil
    from time import monotonic

    from beeone_app.retail.fiscalization import fiscalize

    started = monotonic()
    doc = _own(receipt)
    _check_pay_shift(doc)
    if not doc.get("inventory"):
        frappe.throw(_(EMPTY))
    cash, card = flt(cash, 2), flt(card, 2)
    total = flt(doc.document_amount, 2)
    rest = flt(max(0, total - cash), 2)
    if card > rest:
        frappe.throw(_(CARD_OVER_REST).format(f"{card:.2f}", f"{rest:.2f}"))
    doc.set("payments", [])
    if card:
        doc.append("payments", {"payment_kind": "card", "amount": card, "auth_code": cstr(auth_code).strip() or None,
                                "rrn": cstr(rrn).strip() or None, "card_mask": cstr(card_mask).strip() or None})
        if not doc.acquiring_contract:
            doc.acquiring_contract = frappe.db.get_value("POS Register", doc.pos_register, "acquiring_contract")
    if cash:
        doc.append("payments", {"payment_kind": "cash", "amount": cash})
    doc.check_payment_sum()
    received = flt(cash_received, 2) if cash_received not in (None, "") else cash
    change = flt(max(0, received - cash), 2) if cash else 0
    doc._payment_edited = True
    doc._cash_received_edited = True
    doc.cash_received, doc.change = received, change
    doc.save()
    _event("pay.confirm", doc, session_id, duration_ms=ceil((monotonic() - started) * 1000),
           cash=cash, card=card, received=received, change=change, total=total)
    result = fiscalize(doc.name, tax=tax, pay=pay_table, session_id=session_id)
    # the fiscalization reads the receipt again: the cash handed over and the change are the cashier's
    frappe.db.set_value(RECEIPT, doc.name, {"cash_received": received, "change": change}, update_modified=False)
    doc.reload()
    return _paid(doc, result)


@frappe.whitelist()
def confirm_fiscal(receipt, result, session_id=None):
    """The result of the MG task from the cash program: the fiscal number goes to the receipt, it is posted.

    A repeated confirmation with the same result changes nothing (accept of the contract is idempotent).
    """
    from beeone_app.retail.fiscalization import accept

    doc = _own(receipt)
    kept = frappe.db.get_value(RECEIPT, doc.name, ["cash_received", "change"], as_dict=True)
    answer = accept(doc.name, result, session_id=session_id)
    frappe.db.set_value(RECEIPT, doc.name, {"cash_received": kept.cash_received, "change": kept.change}, update_modified=False)
    doc.reload()
    return _paid(doc, answer)


def _log(event, pos_register, shift=None, session_id=None, document_type=None, document=None, level="info",
         message=None, **data):
    """An event of the server (groups «Зміна», «Повернення», «Права», «Програма каси», «Режим касира»)."""
    from beeone_app.retail.pos_log import log_event

    log_event(event, level=level, message=message, data=data, session_id=session_id, pos_register=pos_register,
              shift=shift, document_type=document_type if document else None, document=document)


def _register_of_shift(shift):
    """The register of the shift, when the user is its cashier (the server checks it at every action)."""
    register = frappe.db.get_value("POS Shift", shift, "pos_register")
    if not register:
        frappe.throw(_("Зміну {0} не знайдено").format(shift), frappe.DoesNotExistError)
    _state(register)
    return register


def _denied(what, pos_register, shift=None, session_id=None):
    """A refusal for a missing right: `perm.denied` in the journal, then the message to the cashier."""
    _log("perm.denied", pos_register, shift, session_id, level="warning", message=_(what), action=what)
    frappe.db.commit()
    # a validation error, not a PermissionError: the screen shows the text in its banner (no «Not permitted» window)
    frappe.throw(_(what))


def _task_sent(operation, task, pos_register, shift=None, session_id=None):
    """`fiscal.request`: the task of «Апаратний РРО MG» goes to the page, nothing is written before its confirmation."""
    _log("fiscal.request", pos_register, shift, session_id, "POS Shift", shift, operation=operation,
         provider="mg_helpmicro", task_id=task["task_id"])


def _confirmed(operation, confirm, pos_register, shift=None, session_id=None):
    """The confirmation of a task: `fiscal.response`, or `fiscal.error` (committed) with the text shown to the cashier."""
    from frappe.beeone.providers.fiscal import FiscalError

    try:
        result = confirm()
    except FiscalError as exc:
        _log("fiscal.error", pos_register, shift, session_id, "POS Shift", shift, level="error", message=str(exc),
             operation=operation, shown="server")
        frappe.db.commit()
        raise
    if not result.get("repeated"):
        _log("fiscal.response", pos_register, shift or result.get("name"), session_id, "POS Shift", shift or result.get("name"),
             operation=operation, provider="mg_helpmicro", z_report_no=result.get("z_report_no"))
    return result


@frappe.whitelist()
def open_shift(pos_register, session_id=None):
    """«Відкрити зміну»; on «Апаратний РРО MG» the answer is `{"task": …}` for the cash program, then `confirm_open_shift`."""
    from beeone_app.retail import shift_service

    _state(pos_register)
    result = shift_service.open_shift(pos_register)
    if result.get("task"):
        _task_sent("open_shift", result["task"], pos_register, session_id=session_id)
        return result
    _log("shift.open", pos_register, result["name"], session_id, "POS Shift", result["name"], shift_id=result.get("shift_id"))
    return result


@frappe.whitelist()
def confirm_open_shift(pos_register, result, session_id=None):
    """The result of the MG task «Відкрити зміну» from the cash program: the shift is created; a repeat changes nothing."""
    from beeone_app.retail import shift_service

    _state(pos_register)
    answer = _confirmed("open_shift", lambda: shift_service.confirm_open_shift(pos_register, result), pos_register,
                        session_id=session_id)
    if not answer.get("repeated"):
        _log("shift.open", pos_register, answer["name"], session_id, "POS Shift", answer["name"], shift_id=answer.get("shift_id"))
    return answer


def _x_logged(register, shift, session_id, result):
    _log("shift.x_report", register, shift, session_id, "POS Shift", shift,
         **{k: flt(v) for k, v in result.items() if k != "repeated"})


@frappe.whitelist()
def x_report(shift, session_id=None):
    from beeone_app.retail import shift_service

    register = _register_of_shift(shift)
    result = shift_service.x_report(shift)
    if result.get("task"):
        _task_sent("x_report", result["task"], register, shift, session_id)
        return result
    _x_logged(register, shift, session_id, result)
    return result


@frappe.whitelist()
def confirm_x_report(shift, result, session_id=None):
    """The result of the MG task «X-звіт»: the device printed it, the snapshot of the shift is written."""
    from beeone_app.retail import shift_service

    register = _register_of_shift(shift)
    answer = _confirmed("x_report", lambda: shift_service.confirm_x_report(shift, result), register, shift, session_id)
    if not answer.get("repeated"):
        _x_logged(register, shift, session_id, answer)
    return answer


def _close_logged(register, shift, session_id, result, counted_cash):
    _log("shift.close", register, shift, session_id, "POS Shift", shift, counted_cash=flt(counted_cash),
         expected_cash=flt(result.get("expected_cash")), cash_difference=flt(result.get("cash_difference")),
         z_report_no=result.get("z_report_no"), z_difference=result.get("z_difference"))


@frappe.whitelist()
def close_shift(shift, counted_cash, session_id=None):
    from beeone_app.retail import shift_service, shift_states

    register = _register_of_shift(shift)
    if not shift_states.can_close(frappe._dict(pos_register=register)):
        _denied(shift_states.NO_CLOSE_RIGHT, register, shift, session_id)
    _set_current(None)
    result = shift_service.close_shift(shift, counted_cash)
    if result.get("task"):
        _task_sent("close_shift", result["task"], register, shift, session_id)
        return result
    _close_logged(register, shift, session_id, result, counted_cash)
    return result


@frappe.whitelist()
def confirm_close_shift(shift, result, session_id=None):
    """The result of the MG task «Закрити зміну (Z-звіт)»: the shift is closed; a repeat changes nothing."""
    from beeone_app.retail import shift_service, shift_states

    register = _register_of_shift(shift)
    if not shift_states.can_close(frappe._dict(pos_register=register)):
        _denied(shift_states.NO_CLOSE_RIGHT, register, shift, session_id)
    answer = _confirmed("close_shift", lambda: shift_service.confirm_close_shift(shift, result), register, shift, session_id)
    if not answer.get("repeated"):
        _close_logged(register, shift, session_id, answer, frappe.db.get_value("POS Shift", shift, "counted_cash"))
    return answer


@frappe.whitelist()
def expected_cash(shift):
    """The cash the drawer should have now (for «Закрити зміну»): the X-report of the device."""
    from beeone_app.retail import shift_service

    _register_of_shift(shift)
    if _provider_of(frappe.db.get_value("POS Shift", shift, "pos_register")) == "mg_helpmicro":
        # the MG device returns no totals: the cash of the drawer is the opening cash and the documents of the shift
        doc = frappe.get_doc("POS Shift", shift)
        doc.check_permission("write")
        doc.update(shift_service._document_totals(shift))
        from beeone_app.retail.doctype.pos_shift.pos_shift_form import calculate_totals

        calculate_totals(doc)
        return {"expected_cash": flt(doc.expected_cash)}
    return {"expected_cash": flt(shift_service.x_report(shift).get("expected_cash"))}


def _provider_of(pos_register):
    setting = frappe.db.get_value("POS Register", pos_register, "fiscal_device")
    return setting and frappe.db.get_value("Fiscal Device Setting", setting, "provider")


# ---------------------------------------------------------------- discount, client, card (ROZ-304)

MANAGER_ROLES = ("Керівник", "Адміністратор")


def _manager_override(manager_pin=None, pos_register=None, shift=None, session_id=None, action=None) -> str | None:
    """The PIN of the manager (right `cashier_manager_pin`) lifts the limit once: the manager whose PIN it is, or a
    refusal (`perm.denied` without the PIN; after too many wrong PINs the register and shift are locked for a while).
    Without a PIN — None."""
    from beeone_app.retail import manager_pin as pins

    if not cstr(manager_pin).strip():
        return None

    def denied(message, attempts):
        _log("perm.denied", pos_register, shift, session_id, level="warning", message=message, action=action,
             right=pins.PIN_FIELD, attempts=attempts)
        frappe.db.commit()

    return pins.check(manager_pin, pos_register, shift, on_denied=denied)


@frappe.whitelist()
def set_discount(receipt, idx=None, percent=None, amount=None, manager_pin=None, session_id=None):
    """«Знижка»: of the selected row or of the whole receipt, in percent or as an amount; over the limit of the role
    the PIN of a manager is asked."""
    from beeone_app.retail import discounts

    doc = _own(receipt)
    manager = _manager_override(manager_pin, doc.pos_register, doc.shift, session_id, "discount")
    override = bool(manager)
    percent = None if percent in (None, "") else flt(percent)
    amount = None if amount in (None, "") else flt(amount)
    if percent is None and amount is None:
        frappe.throw(_("Вкажіть відсоток або суму знижки"))
    if idx not in (None, "", 0, "0"):
        discounts.set_manual_row_discount(doc, _row(doc, idx), percent=percent, amount=amount, manager_override=override)
        discounts._recalc_totals(doc)
    else:
        discounts.apply_document_discount(doc, percent=percent, amount=amount, manager_override=override)
    result = {"receipt": _save(doc)}
    # the PIN of the manager is only a fact in the journal: who confirmed, never the PIN
    _event("cart.discount", doc, session_id, kind="row" if idx not in (None, "", 0, "0") else "receipt", idx=idx,
           percent=percent, amount=amount, manager_override=override, manager=manager)
    return result


@frappe.whitelist()
def clear_discount(receipt, session_id=None):
    """The manual discounts go; the automatic and card ones come back."""
    from beeone_app.retail import discounts

    doc = _own(receipt)
    for row in doc.get("inventory") or []:
        discounts.mark_manual(row, False)
    discounts.recalc_discounts(doc)
    result = {"receipt": _save(doc)}
    _event("cart.discount", doc, session_id, kind="clear")
    return result


@frappe.whitelist()
def find_client(text):
    """Discount cards by the code / number, customers by the name, the phone or the code."""
    text = cstr(text).strip()
    if not text:
        return []
    like = f"%{text}%"
    out = []
    for card in frappe.get_all(
        "Discount Card",
        filters={"disabled": 0},
        or_filters={"card_code": text, "code": text, "title": ["like", like]},
        fields=["name", "title", "card_code", "owner_counterparty", "current_percent"],
        limit=10,
        ignore_permissions=True,
    ):
        owner = card.owner_counterparty and frappe.db.get_value("Counterparty", card.owner_counterparty, "counterparty_name")
        out.append({"kind": "card", "name": card.name, "title": card.title or card.card_code,
                    "detail": " · ".join(x for x in (owner, f"{flt(card.current_percent):g} %") if x)})
    meta = frappe.get_meta("Counterparty")
    or_filters = {f: ["like", like] for f in ("counterparty_name", "edrpou", "itn", "phone") if meta.has_field(f)}
    for c in frappe.get_all("Counterparty", or_filters=or_filters, fields=["name", "counterparty_name"], limit=10, ignore_permissions=True):
        out.append({"kind": "client", "name": c.name, "title": c.counterparty_name or c.name, "detail": ""})
    return out


def _receipt_for(pos_register, receipt=None):
    if receipt:
        return _own(receipt)
    state = _open_shift_of(pos_register)
    return _current(state["shift"]) or _new_receipt(pos_register)


@frappe.whitelist()
def set_client(pos_register, kind, name=None, receipt=None):
    """«Клієнт»: a discount card (its owner becomes the customer, its percent the discount) or a customer;
    an empty name returns the retail customer of the register."""
    from beeone_app.retail.doctype.pos_receipt import pos_receipt_form as form

    doc = _receipt_for(pos_register, receipt)
    if kind == "card":
        doc.discount_card = name or None
        form.on_change_discount_card(doc)
    else:
        doc.discount_card = None
        if name:
            doc.counterparty = name
            form.on_change_counterparty(doc)
        else:
            form.on_change_discount_card(doc)
    return {"receipt": _save(doc)}


def _view_client(doc):
    if doc.discount_card:
        return frappe.db.get_value("Discount Card", doc.discount_card, "title") or doc.discount_card
    retail = frappe.db.get_value("POS Register", doc.pos_register, "retail_customer")
    if doc.counterparty and doc.counterparty != retail:
        return frappe.db.get_value("Counterparty", doc.counterparty, "counterparty_name") or doc.counterparty
    return None


# ---------------------------------------------------------------- return by receipt (ROZ-305, docs «Повернення по чеку»)

RETURN = "POS Return"
NO_REFUND_RIGHT = "Немає права оформлювати повернення на цій касі"
NOT_FISCALIZED = "Чек не фіскалізовано"
ALL_RETURNED = "Чек уже повернено повністю"


def _returned(receipt) -> dict:
    """{receipt row: quantity already returned} by the posted returns of the receipt."""
    rows = frappe.db.sql(
        """select i.receipt_row, sum(i.qty) from "tabPOS Return Item" i join "tabPOS Return" r on r.name = i.parent
        where r.receipt = %s and r.docstatus = 1 group by i.receipt_row""",
        receipt,
    )
    return {cint(k): flt(v) for k, v in rows}


@frappe.whitelist()
def find_sale(text, pos_register=None, session_id=None):
    """A fiscalized receipt by its fiscal number or its number, with the quantities that can still be returned."""
    text = cstr(text).strip()
    _log("refund.find", pos_register, session_id=session_id, text=text)
    name = frappe.db.get_value(RECEIPT, {"fiscal_code": text}) or frappe.db.get_value(RECEIPT, {"name": text})
    if not name:
        frappe.throw(_("Чек {0} не знайдено").format(text))
    doc = frappe.get_doc(RECEIPT, name)
    if doc.receipt_status not in ("fiscalized", "offline_pending", "returned") or doc.docstatus != 1:
        frappe.throw(_(NOT_FISCALIZED))
    returned = _returned(doc.name)
    rows = []
    for row in doc.inventory:
        left = flt(row.qty) - returned.get(row.idx, 0)
        if left > 0:
            rows.append({"idx": row.idx, "item_name": frappe.db.get_value("Item", row.item, "item_name") or row.item,
                         "qty": left, "sold": flt(row.qty), "price": flt(row.total) / flt(row.qty) if flt(row.qty) else 0})
    if not rows:
        frappe.throw(_(ALL_RETURNED))
    kinds = {p.payment_kind for p in doc.payments}
    return {"receipt": doc.name, "fiscal_code": doc.fiscal_code, "date": frappe.utils.formatdate(doc.posting_date),
            "total": flt(doc.document_amount), "rows": rows, "payment_kind": "card" if kinds == {"card"} else "cash"}


def _new_return(pos_register, shift, sale, rows, reason, payment_kind):
    """The return (not saved) of the chosen rows of the sale; the quantities are checked against the posted returns."""
    returned = _returned(sale.name)
    by_idx = {r.idx: r for r in sale.inventory}
    ret = frappe.new_doc(RETURN)
    ret.update({
        "posting_date": frappe.utils.nowdate(), "posting_time": frappe.utils.nowtime(), "receipt": sale.name,
        "organization": sale.organization, "pos_register": pos_register, "shift": shift,
        "warehouse": frappe.db.get_value("POS Register", pos_register, "warehouse") or sale.warehouse,
        "cashier": frappe.session.user, "reason": cstr(reason).strip(), "receipt_status": "draft",
        "counterparty": sale.counterparty, "contract": sale.contract, "currency": sale.currency, "fiscal_mode": "online",
    })
    for want in rows or []:
        src = by_idx.get(cint(want.get("idx")))
        qty = flt(want.get("qty"))
        if not src or qty <= 0:
            continue
        if qty > flt(src.qty) - returned.get(src.idx, 0) + 1e-9:
            frappe.throw(_("Рядок {0}: повернути можна не більше {1}").format(src.idx, flt(src.qty) - returned.get(src.idx, 0)))
        part = qty / flt(src.qty)
        ret.append("inventory", {
            "receipt_row": src.idx, "item": src.item, "item_variant": src.item_variant, "batch": src.batch, "qty": qty,
            "uom": src.uom, "conversion_factor": src.conversion_factor, "price": src.price,
            "amount": flt(flt(src.amount) * part, 2), "vat_rate": src.vat_rate,
            "vat_amount": flt(flt(src.vat_amount) * part, 2), "total": flt(flt(src.total) * part, 2), "restock": 1,
        })
    if not ret.get("inventory"):
        frappe.throw(_("Виберіть товари для повернення"))
    ret.document_amount = flt(sum(flt(r.total) for r in ret.inventory), 2)
    ret.vat_amount = flt(sum(flt(r.vat_amount) for r in ret.inventory), 2)
    ret.append("payments", {"payment_kind": "card" if payment_kind == "card" else "cash", "amount": ret.document_amount})
    return ret


def _check_return_cash(ret):
    """A cash refund over the cash of the POS register is refused before the device prints it (T-2614)."""
    from beeone_app.retail import balances
    from beeone_app.retail.doctype.pos_return import pos_return_movements as moves

    balances.check_before_device(moves.pos_cash_rows(ret), message=moves.NOT_ENOUGH_CASH)


def _refund_payload(ret, sale, payment_kind, receipt_uid):
    from beeone_app.retail.fiscal.mapping import to_minor, to_thousandths
    from beeone_app.retail.fiscalization import _vat_group

    goods = []
    for row in ret.inventory:
        quantity, amount = to_thousandths(row.qty), to_minor(row.total)
        price = to_minor(flt(row.total) / flt(row.qty))
        gross = round(price * quantity / 1000)
        goods.append({"code": frappe.db.get_value("Item", row.item, "item_code") or row.item, "name": frappe.db.get_value("Item", row.item, "item_name"),
                      "quantity": quantity, "price": price, "discount": gross - amount, "vat_group": _vat_group(row.vat_rate)})
    paid = to_minor(ret.document_amount)
    return {"id": receipt_uid, "goods": goods, "payments": {"cash": paid if payment_kind != "card" else 0, "card": paid if payment_kind == "card" else 0},
            "total": paid, "related_id": sale.fiscal_code, "created_at": frappe.utils.now_datetime().isoformat()}


def _post_return(ret, sale, fiscal_code, fiscal_datetime, qr):
    """The fiscal answer to the return, posted; the sale becomes «Повернено» when nothing is left to return."""
    ret.fiscal_code = fiscal_code
    ret.fiscal_datetime = frappe.utils.get_datetime(fiscal_datetime) if fiscal_datetime else frappe.utils.now_datetime()
    ret.fiscal_qr = qr
    ret.receipt_status = "fiscalized"
    ret.flags.receipt_status_command = True
    ret.save()
    ret.submit()
    if all(flt(r.qty) <= _returned(sale.name).get(r.idx, 0) + 1e-9 for r in sale.inventory):
        frappe.db.set_value(RECEIPT, sale.name, "receipt_status", "returned", update_modified=False)


def _return_logged(ret, sale, session_id, payment_kind, override, manager):
    _log("refund.confirm", ret.pos_register, ret.shift, session_id, RETURN, ret.name, receipt=sale.name,
         fiscal_code=ret.fiscal_code, amount=flt(ret.document_amount), payment_kind=payment_kind,
         rows=[{"idx": r.receipt_row, "qty": flt(r.qty)} for r in ret.inventory], reason=ret.reason,
         manager_override=override, manager=manager)


@frappe.whitelist()
def make_return(pos_register, receipt, rows, reason, payment_kind="cash", manager_pin=None, session_id=None, tax=None,
                pay_table=None):
    """«Повернення»: the chosen rows of a fiscalized receipt back to the customer, the money in cash or to the card,
    the refund of the fiscal device (related to the sale), then the posting.

    Without `can_refund` the PIN of a manager allows the return once (docs «Права»: PIN керівника).
    «Апаратний РРО MG» gets back `{"task": …}` for the cash program (`tax` / `pay_table` are the tables of the device
    read by the program); the return is written only with `confirm_return`."""
    from uuid import uuid4

    from frappe.beeone.providers.fiscal import FiscalError, FiscalOffline

    from beeone_app.retail import shift_service
    from beeone_app.retail.fiscal.registry import resolve_device
    from beeone_app.retail.fiscal.secrets import strip_secrets

    state = _open_shift_of(pos_register)
    manager = None
    if not (
        frappe.db.get_value("POS Register Cashier", {"parent": pos_register, "user": frappe.session.user}, "can_refund")
        or set(MANAGER_ROLES) & set(frappe.get_roles())
    ):
        manager = _manager_override(manager_pin, pos_register, state["shift"], session_id, "refund")
        if not manager:
            _denied(NO_REFUND_RIGHT, pos_register, state["shift"], session_id)
    override = bool(manager)
    if not cstr(reason).strip():
        frappe.throw(_("Вкажіть причину повернення"))
    sale = frappe.get_doc(RECEIPT, receipt)
    rows = frappe.parse_json(rows) if isinstance(rows, str) else rows
    payment_kind = "card" if payment_kind == "card" else "cash"
    ret = _new_return(pos_register, state["shift"], sale, rows, reason, payment_kind)
    _check_return_cash(ret)
    device_name = frappe.db.get_value("POS Register", pos_register, "fiscal_device")

    if _provider_of(pos_register) == "mg_helpmicro":
        tax = frappe.parse_json(tax) if isinstance(tax, str) else tax
        pay_table = frappe.parse_json(pay_table) if isinstance(pay_table, str) else pay_table
        if not isinstance(tax, list) or not isinstance(pay_table, list) or not all(isinstance(r, dict) for r in tax + pay_table):
            frappe.throw(_("Передайте таблиці Tax і Pay апарата MG"))
        uid = str(uuid4())
        payload = {**_refund_payload(ret, sale, payment_kind, uid), "cashier": frappe.session.user, "Tax": tax, "Pay": pay_table}
        try:
            client = resolve_device(device_name).refund(payload)
        except FiscalError as exc:
            raise FiscalError(strip_secrets(str(exc), device_name)) from None
        task = shift_service._issue(
            client, device_name, shift_service._ref("POS Shift", state["shift"]), shift=state["shift"],
            pos_register=pos_register, receipt=sale.name, receipt_uid=uid, reason=ret.reason, payment_kind=payment_kind,
            rows=[{"idx": r.receipt_row, "qty": flt(r.qty)} for r in ret.inventory], total=payload["total"],
            Tax=tax, Pay=pay_table, manager_override=override, manager=manager,
        )
        _task_sent("refund", task, pos_register, state["shift"], session_id)
        return {"task": task}

    ret.insert()
    try:
        answer = resolve_device(device_name).refund(_refund_payload(ret, sale, payment_kind, ret.receipt_uid)) or {}
    except (FiscalError, FiscalOffline) as exc:
        message = strip_secrets(str(exc), device_name)
        frappe.db.set_value(RETURN, ret.name, {"receipt_status": "fiscal_error", "provider_message": message})
        frappe.db.commit()
        frappe.throw(message)
    ret.reload()
    _post_return(ret, sale, answer.get("fiscal_code"), answer.get("fiscal_datetime"), answer.get("qr"))
    _return_logged(ret, sale, session_id, payment_kind, override, manager)
    return {"name": ret.name, "fiscal_code": ret.fiscal_code, "amount": ret.document_amount}


def _accept_return(pos_register, response, issued):
    """The refund of MG printed: the return of the task is created and posted now; a repeat returns the same return."""
    from frappe.beeone.providers.fiscal import FiscalError

    from beeone_app.retail import shift_service as ss
    from beeone_app.retail.fiscal.mapping import to_minor
    from beeone_app.retail.fiscal.mg_helpmicro import parse_result
    from beeone_app.retail.fiscal.secrets import strip_secrets

    response = ss._response(response)
    frappe.db.get_value("POS Register", pos_register, "name", for_update=True)
    done = ss._accepted("refund", response, RETURN)
    if done:
        if frappe.db.get_value(RETURN, done["name"], "pos_register") != pos_register:
            raise FiscalError(_(ss.INVALID_TASK))
        return done
    state = _open_shift_of(pos_register)
    device_name = ss._register_device(pos_register)
    task = ss._task_of(ss._ref("POS Shift", state["shift"]), "refund", response, device_name)
    issued.update(task)
    try:
        answer = parse_result(task, response)
    except FiscalError as exc:
        raise FiscalError(strip_secrets(str(exc), device_name)) from None
    sale = frappe.get_doc(RECEIPT, task["receipt"])
    ret = _new_return(pos_register, state["shift"], sale, task["rows"], task["reason"], task["payment_kind"])
    if to_minor(ret.document_amount) != task["total"]:
        raise FiscalError(_(ss.INVALID_TASK))
    ret.receipt_uid = task["receipt_uid"]
    ret.insert()
    _post_return(ret, sale, answer["fiscal_code"], answer["fiscal_datetime"], answer["qr"])
    result = {"name": ret.name, "fiscal_code": ret.fiscal_code, "amount": flt(ret.document_amount),
              "message": answer["warning"]}
    ss._store(ret, "refund", response, result)
    return result


@frappe.whitelist()
def confirm_return(pos_register, result, session_id=None):
    """The result of the MG task «Повернення» from the cash program: the return is written and posted only now;
    a repeated confirmation with the same result changes nothing, another result is refused."""
    _state(pos_register)
    shift = _current_shift(pos_register)
    shift = shift and shift.name
    issued = {}
    answer = _confirmed("refund", lambda: _accept_return(pos_register, result, issued), pos_register, shift, session_id)
    if not answer.get("repeated"):
        ret = frappe.get_doc(RETURN, answer["name"])
        _return_logged(ret, frappe.get_doc(RECEIPT, ret.receipt), session_id, issued["payment_kind"],
                       issued["manager_override"], issued["manager"])
    return answer


# ---------------------------------------------------------------- service cash in / out (docs «Службове внесення / видача»)


MOVEMENT = "POS Cash Movement"


def _new_movement(pos_register, shift, kind, amount, purpose):
    register = frappe.db.get_value("POS Register", pos_register, ["organization", "cash_box", "currency"], as_dict=True)
    return frappe.get_doc({
        "doctype": MOVEMENT, "posting_date": frappe.utils.nowdate(), "posting_time": frappe.utils.nowtime(),
        "operation_kind": kind, "organization": register.organization, "pos_register": pos_register, "shift": shift,
        "cash_box": register.cash_box, "counterparty_kind": "cash_box", "amount": amount, "currency": register.currency,
        "purpose": cstr(purpose).strip() or None, "cashier": frappe.session.user, "receipt_status": "draft",
    })


def _check_movement_cash(doc):
    """«Видача» over the cash of the POS register, «Внесення» over the cash box of the organization: refused before
    the device prints the service receipt (T-2614)."""
    from beeone_app.retail import balances
    from beeone_app.retail.doctype.pos_cash_movement import pos_cash_movement_movements as moves

    balances.check_before_device(moves.pos_cash_rows(doc), moves.cash_rows(doc))


def _post_movement(doc, fiscal_code):
    doc.fiscal_code = fiscal_code
    doc.receipt_status = "fiscalized"
    doc.save()
    doc.submit()


def _movement_logged(doc, session_id):
    _log("shift.cash_in" if doc.operation_kind == "service_in" else "shift.cash_out", doc.pos_register, doc.shift, session_id,
         MOVEMENT, doc.name, amount=flt(doc.amount), purpose=doc.purpose, fiscal_code=doc.fiscal_code)


@frappe.whitelist()
def cash_movement(pos_register, kind, amount, purpose=None, session_id=None):
    """«Внесення» / «Видача»: the document, the service receipt of the fiscal device, then the posting.

    «Апаратний РРО MG» gets back `{"task": …}` for the cash program; the document is written only with
    `confirm_cash_movement`."""
    from frappe.beeone.providers.fiscal import FiscalError, FiscalOffline

    from beeone_app.retail import shift_service
    from beeone_app.retail.fiscal.mapping import to_minor
    from beeone_app.retail.fiscal.registry import resolve_device
    from beeone_app.retail.fiscal.secrets import strip_secrets

    state = _open_shift_of(pos_register)
    kind = "service_out" if kind == "service_out" else "service_in"
    amount = flt(amount, 2)
    if amount <= 0:
        frappe.throw(_("Вкажіть суму"))
    device_name = frappe.db.get_value("POS Register", pos_register, "fiscal_device")
    doc = _new_movement(pos_register, state["shift"], kind, amount, purpose)
    _check_movement_cash(doc)
    device = resolve_device(device_name)
    service = device.service_in if kind == "service_in" else device.service_out
    if _provider_of(pos_register) == "mg_helpmicro":
        task = shift_service._issue(service(to_minor(amount)), device_name, shift_service._ref("POS Shift", state["shift"]),
                                    shift=state["shift"], pos_register=pos_register, amount=amount, purpose=doc.purpose)
        _task_sent(kind, task, pos_register, state["shift"], session_id)
        return {"task": task}
    doc.insert()
    try:
        answer = service(to_minor(amount)) or {}
    except (FiscalError, FiscalOffline) as exc:
        message = strip_secrets(str(exc), device_name)
        frappe.db.set_value(MOVEMENT, doc.name, {"receipt_status": "fiscal_error", "provider_message": message})
        frappe.db.commit()
        frappe.throw(message)
    doc.reload()
    _post_movement(doc, answer.get("fiscal_code"))
    _movement_logged(doc, session_id)
    return {"name": doc.name, "fiscal_code": doc.fiscal_code}


def _accept_movement(pos_register, response):
    """The service receipt of MG printed: the cash movement of the task is created and posted now."""
    import re

    from frappe.beeone.providers.fiscal import FiscalError

    from beeone_app.retail import shift_service as ss
    from beeone_app.retail.fiscal.mg_helpmicro import number

    response = ss._response(response)
    operation = response.get("operation")
    if operation not in ("service_in", "service_out"):
        raise FiscalError(_(ss.INVALID_TASK))
    frappe.db.get_value("POS Register", pos_register, "name", for_update=True)
    done = ss._accepted(operation, response, MOVEMENT)
    if done:
        if frappe.db.get_value(MOVEMENT, done["name"], "pos_register") != pos_register:
            raise FiscalError(_(ss.INVALID_TASK))
        return done
    state = _open_shift_of(pos_register)
    device_name = ss._register_device(pos_register)
    task = ss._task_of(ss._ref("POS Shift", state["shift"]), operation, response, device_name)
    body = ss._check(task, response, device_name)
    # the tape object of the device: the IO row of the task and the number of the fiscal document
    printed = [r.get("IO") for r in body.get("IO") or [] if isinstance(r, dict)]
    expected = task["body"]["IO"][0]["IO"]["sum"]
    if len(printed) != 1 or not isinstance(printed[0], dict) or number(printed[0].get("sum")) != expected or not re.fullmatch(
        r"[1-9][0-9]{0,39}", str(body.get("DI", ""))
    ):
        raise FiscalError(_(ss.INVALID_TASK))
    doc = _new_movement(pos_register, state["shift"], operation, task["amount"], task["purpose"])
    doc.insert()
    _post_movement(doc, str(body["DI"]))
    result = {"name": doc.name, "fiscal_code": doc.fiscal_code}
    ss._store(doc, operation, response, result)
    return result


@frappe.whitelist()
def confirm_cash_movement(pos_register, result, session_id=None):
    """The result of the MG task «Внесення» / «Видача» from the cash program: the document is written and posted only
    now; a repeated confirmation with the same result changes nothing, another result is refused."""
    _state(pos_register)
    shift = _current_shift(pos_register)
    shift = shift and shift.name
    response = frappe.parse_json(result) if isinstance(result, str) else result
    operation = response.get("operation") if isinstance(response, dict) else None
    answer = _confirmed(operation or "service_in", lambda: _accept_movement(pos_register, result), pos_register, shift,
                        session_id)
    if not answer.get("repeated"):
        _movement_logged(frappe.get_doc(MOVEMENT, answer["name"]), session_id)
    return answer


# ---------------------------------------------------------------- receipt copy, drawer, diagnostics, exit (ROZ-305)

NO_RECEIPT_TO_COPY = "У зміні ще немає фіскалізованого чека"
NO_DRAWER = "Грошова скринька не підключена: для неї потрібна програма каси"
DIAGNOSTICS_SENT = "Діагностику надіслано, номер {0}"
COPY_FORMAT = "pos_receipt_copy"


def _known_register(pos_register):
    """The register for an event that must never fail («Надіслати діагностику», «Вийти»): only one of the user."""
    return pos_register if pos_register and pos_register in _own_registers(frappe.session.user) else None


def _client_task(task, pos_register, **extra):
    """A task of «Апаратний РРО MG» for the cash program: the device of the register and the checksum."""
    from beeone_app.retail.fiscal.mg_helpmicro import task_payload

    return task_payload(task, frappe.db.get_value("POS Register", pos_register, "fiscal_device"), **extra)


@frappe.whitelist()
def receipt_copy(pos_register, session_id=None):
    """«Копія чека»: the last fiscalized receipt of the shift — a copy on the device «Апаратний РРО MG» (the task for
    the cash program), otherwise a repeated print of the receipt with the mark «Не фіскальний документ»."""
    from urllib.parse import urlencode

    from beeone_app.retail.fiscal.registry import resolve_device

    state = _open_shift_of(pos_register)
    rows = frappe.get_all(
        RECEIPT,
        filters={"shift": state["shift"], "docstatus": 1, "receipt_status": ["in", ["fiscalized", "returned"]]},
        fields=["name", "fiscal_code"],
        order_by="fiscal_datetime desc, creation desc",
        limit=1,
    )
    if not rows:
        frappe.throw(_(NO_RECEIPT_TO_COPY))
    last = rows[0]
    task = None
    setting = frappe.db.get_value("POS Register", pos_register, "fiscal_device")
    if setting and frappe.db.get_value("Fiscal Device Setting", setting, "provider") == "mg_helpmicro":
        task = _client_task(resolve_device(setting).copy_receipt(), pos_register, receipt=last.name)
    print_url = "/printview?" + urlencode({"doctype": RECEIPT, "name": last.name, "format": COPY_FORMAT, "trigger_print": 1})
    _log("receipt.copy", pos_register, state["shift"], session_id, RECEIPT, last.name, fiscal_code=last.fiscal_code,
         via="device" if task else "print")
    return {"receipt": last.name, "fiscal_code": last.fiscal_code, "task": task, "print_url": None if task else print_url}


@frappe.whitelist()
def open_drawer(pos_register, session_id=None):
    """«Відкрити скриньку»: the drawer is opened by the cash program of the register (`drawer/open`)."""
    state = _state(pos_register)
    agent = frappe.db.get_value("POS Agent", {"pos_register": state["pos_register"], "revoked": 0}, "agent_id")
    if not agent:
        _log("agent.drawer", pos_register, state.get("shift"), session_id, level="warning", message=_(NO_DRAWER),
             supported=False)
        frappe.db.commit()
        frappe.throw(_(NO_DRAWER))
    _log("agent.drawer", pos_register, state.get("shift"), session_id, supported=True, agent_id=agent, command="drawer/open")
    return {"command": "drawer/open", "agent_id": agent}


@frappe.whitelist()
def send_diagnostics(pos_register=None, session_id=None, page_state=None):
    """«Надіслати діагностику»: the state of the page in the journal (`agent.diagnostics`) and the number of the
    session for the administrator; works always, also when the workplace did not load."""
    from uuid import uuid4

    session_id = cstr(session_id).strip()[:36] or str(uuid4())
    page_state = frappe.parse_json(page_state) if isinstance(page_state, str) and page_state else page_state
    register = _known_register(pos_register)
    shift = _current_shift(register) if register else None
    _log("agent.diagnostics", register, shift and shift.name, session_id, message=_(DIAGNOSTICS_SENT).format(session_id),
         page=page_state or {})
    return {"session_id": session_id, "message": _(DIAGNOSTICS_SENT).format(session_id)}


@frappe.whitelist()
def logout(pos_register=None, session_id=None):
    """«Вийти»: the end of the session in the journal (`kiosk.logout`); the page then ends the login session."""
    from beeone_app.retail import kiosk

    register = _known_register(pos_register)
    shift = _current_shift(register) if register else None
    _log("kiosk.logout", register, shift and shift.name, session_id, pos_only=kiosk.is_pos_only())
    return {"ok": True}
