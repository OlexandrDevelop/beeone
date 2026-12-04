# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Control of negative balances of the registers «Stock» (SKL-012) and «Stock In Warehouses» (SKL-013)."""

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.core import balances as core_balances
from beeone_app.core.balances import check_negative

REGISTER = "Stock"
KEY_DIMENSIONS = (
    "organization",
    "warehouse",
    "item",
    "item_variant",
    "batch",
    "customer_order",
    "production_order",
)
NEGATIVE_STOCK_POSTER_ROLE = "Negative Stock Poster"
CONSTANT = "allow_negative_stock"


def _number(value):
    """A quantity without extra zeros and with a decimal comma: 12, 2,5."""
    text = f"{flt(value, 6):f}".rstrip("0").rstrip(".")
    return (text or "0").replace(".", ",")


def _allow_negative():
    """Negative balances are allowed only when the constant is on and the user has the right."""
    from beeone_app.company.settings import is_enabled

    return bool(is_enabled(CONSTANT)) and NEGATIVE_STOCK_POSTER_ROLE in frappe.get_roles()


def _balance_before(key, expense):
    """Balance before the document: the balance after the posting plus the expense of the document."""
    filters = {d: v for d, v in key.items() if v}
    rows = core_balances.current_balance(REGISTER, filters=filters, lock=True, resources=["qty"])
    exact = [r for r in rows if all((r.get(d) or None) == (key.get(d) or None) for d in KEY_DIMENSIONS)]
    return sum(flt(r.get("qty")) for r in exact) + expense


def check_stock(doc, movements):
    """Check the keys of the register «Stock» changed by `doc`: free balance and reserves are separate.

    `movements` is the dict {register: rows} of the document; the expense rows of a key are summed.
    """
    rows = (movements or {}).get(REGISTER) or []
    # when a posting is cancelled, the income rows are the ones that are taken away
    unposting = doc.docstatus == 2
    expenses = {}
    for row in rows:
        key = tuple((row.get(d) or None) for d in KEY_DIMENSIONS)
        qty = flt(row.get("qty"))
        if unposting:
            if qty > 0:
                expenses[key] = expenses.get(key, 0.0) + qty
        else:
            expenses.setdefault(key, 0.0)
            if qty < 0:
                expenses[key] += -qty

    for values, expense in expenses.items():
        if expense <= 0 and getattr(doc, "_action", None) == "submit":
            # a first posting that only receives cannot lower a balance (old negative data does not block it)
            continue
        key = dict(zip(KEY_DIMENSIONS, values, strict=True))
        item = frappe.db.get_value("Item", key["item"], "item_name") or key["item"]
        warehouse = frappe.db.get_value("Business Unit", key["warehouse"], "title") or key["warehouse"]
        order = key["customer_order"] or key["production_order"]
        have = _number(_balance_before(key, expense))
        need = _number(expense)
        if order:
            message = _(
                "Недостатньо залишку „{0}“ на складі „{1}“, резерв під „{2}“: потрібно {3}, зарезервовано {4}"
            ).format(item, warehouse, order, need, have)
        else:
            message = _(
                "Недостатньо залишку „{0}“ на складі „{1}“: потрібно {2}, вільно {3}"
            ).format(item, warehouse, need, have)
        check_negative(
            REGISTER,
            KEY_DIMENSIONS,
            "qty",
            message,
            allow=_allow_negative,
            keys=[{d: v for d, v in key.items() if v}],
        )


BIN_REGISTER = "Stock In Warehouses"
BIN_KEY_DIMENSIONS = ("warehouse", "bin", "item", "item_variant", "batch")
NO_BIN = "без комірки"


def check_bin_stock(doc, movements):
    """Check the keys of the register «Stock In Warehouses» changed by `doc`: the balance of a bin is not below 0.

    The key is warehouse / bin / item / variant / batch; an empty bin is its own key «без комірки»,
    bins are never summed. The expense rows of a key are summed; the rule of posting with a violation
    is the same as in `check_stock`.
    """
    rows = (movements or {}).get(BIN_REGISTER) or []
    unposting = doc.docstatus == 2
    expenses = {}
    for row in rows:
        key = tuple((row.get(d) or None) for d in BIN_KEY_DIMENSIONS)
        qty = flt(row.get("qty"))
        if unposting:
            if qty > 0:
                expenses[key] = expenses.get(key, 0.0) + qty
        else:
            expenses.setdefault(key, 0.0)
            if qty < 0:
                expenses[key] += -qty

    for values, expense in expenses.items():
        if expense <= 0 and getattr(doc, "_action", None) == "submit":
            # a first posting that only receives cannot lower a balance (old negative data does not block it)
            continue
        if not expense:
            continue
        key = dict(zip(BIN_KEY_DIMENSIONS, values, strict=True))
        filters = {d: v for d, v in key.items() if v}
        balance = core_balances.current_balance(BIN_REGISTER, filters=filters, lock=True, resources=["qty"])
        exact = [r for r in balance if all((r.get(d) or None) == (key.get(d) or None) for d in BIN_KEY_DIMENSIONS)]
        after = sum(flt(r.get("qty")) for r in exact)
        if after >= 0:
            continue
        if _allow_negative():
            continue
        item = frappe.db.get_value("Item", key["item"], "item_name") or key["item"]
        warehouse = frappe.db.get_value("Business Unit", key["warehouse"], "title") or key["warehouse"]
        if key["bin"]:
            bin_name = frappe.db.get_value("Storage Bin", key["bin"], "title") or key["bin"]
        else:
            bin_name = _(NO_BIN)
        frappe.throw(
            _("Недостатньо залишку „{0}“ у комірці „{1}“ складу „{2}“: потрібно {3}, є {4}").format(
                item, bin_name, warehouse, _number(expense), _number(after + expense)
            ),
            frappe.ValidationError,
        )


ORDER_REGISTER_DIMENSIONS = (
    "organization",
    "warehouse",
    "basis_document_type",
    "basis_document",
    "item",
    "item_variant",
    "batch",
)


def _check_order_register(doc, movements, register, template):
    """Control of an order register (SKL-014): the balance of a basis document must not go below 0.

    The constant `allow_negative_stock` and the right «Posting with negative balances» do not apply:
    the registered and the actual quantities are always compared. The expense rows of a key are summed;
    `x` in the message is the balance before the document (registered − already processed).
    """
    rows = (movements or {}).get(register) or []
    unposting = doc.docstatus == 2
    expenses = {}
    for row in rows:
        key = tuple((row.get(d) or None) for d in ORDER_REGISTER_DIMENSIONS)
        qty = flt(row.get("qty"))
        if unposting:
            if qty > 0:
                expenses[key] = expenses.get(key, 0.0) + qty
        else:
            expenses.setdefault(key, 0.0)
            if qty < 0:
                expenses[key] += -qty

    for values, expense in expenses.items():
        if expense <= 0 and getattr(doc, "_action", None) == "submit":
            # a first posting that only receives cannot lower a balance (old negative data does not block it)
            continue
        key = dict(zip(ORDER_REGISTER_DIMENSIONS, values, strict=True))
        filters = {d: v for d, v in key.items() if v}
        balance = core_balances.current_balance(register, filters=filters, lock=True, resources=["qty"])
        exact = [
            r
            for r in balance
            if all((r.get(d) or None) == (key.get(d) or None) for d in ORDER_REGISTER_DIMENSIONS)
        ]
        after = sum(flt(r.get("qty")) for r in exact)
        if after >= 0:
            continue
        item = frappe.db.get_value("Item", key["item"], "item_name") or key["item"]
        message = _(template).format(item, key["basis_document"], _number(after + expense))
        frappe.throw(message, frappe.ValidationError)


def check_to_receive(doc, movements):
    """The goods receipt order cannot take in more than the invoice registered (register «Stock To Receive»)."""
    _check_order_register(
        doc,
        movements,
        "Stock To Receive",
        "Кількість „{0}“ перевищує очікувану за документом „{1}“ ({2})",
    )


def check_to_ship(doc, movements):
    """The goods issue order cannot ship more than registered (register «Stock To Ship»)."""
    _check_order_register(
        doc,
        movements,
        "Stock To Ship",
        "Кількість „{0}“ перевищує оформлену до відвантаження за документом „{1}“ ({2})",
    )


SERIAL_REGISTER = "Serial Numbers Stock"
SERIAL_KEY_DIMENSIONS = ("serial_number", "warehouse", "bin", "state")
IN_STOCK = "in_stock"


def check_serials(doc, movements):
    """Control of the register «Serial Numbers Stock» (SKL-016), after the movements are written.

    (a) the balance of a key (serial number, warehouse, bin, state) is not below 0;
    (b) the sum of a serial number in the state «in stock» over all warehouses and bins is not above 1.
    The constant `allow_negative_stock` and the right do not apply: a violation always forbids posting.
    """
    rows = (movements or {}).get(SERIAL_REGISTER) or []
    keys = []
    numbers = []
    for row in rows:
        key = tuple((row.get(d) or None) for d in SERIAL_KEY_DIMENSIONS)
        if key not in keys:
            keys.append(key)
        if key[0] not in numbers:
            numbers.append(key[0])

    def serial_title(name):
        return frappe.db.get_value("Serial Number", name, "serial_number") or name

    for values in keys:
        key = dict(zip(SERIAL_KEY_DIMENSIONS, values, strict=True))
        filters = {d: v for d, v in key.items() if v}
        balance = core_balances.current_balance(SERIAL_REGISTER, filters=filters, lock=True, resources=["qty"])
        exact = [
            r for r in balance if all((r.get(d) or None) == (key.get(d) or None) for d in SERIAL_KEY_DIMENSIONS)
        ]
        if sum(flt(r.get("qty")) for r in exact) >= 0:
            continue
        warehouse = frappe.db.get_value("Business Unit", key["warehouse"], "title") or key["warehouse"] or ""
        frappe.throw(
            _("Серійний номер „{0}“ відсутній на складі „{1}“").format(serial_title(key["serial_number"]), warehouse),
            frappe.ValidationError,
        )

    for number in numbers:
        if not number:
            continue
        balance = core_balances.current_balance(
            SERIAL_REGISTER,
            filters={"serial_number": number, "state": IN_STOCK},
            lock=True,
            resources=["qty"],
        )
        total = sum(flt(r.get("qty")) for r in balance if r.get("serial_number") == number and r.get("state") == IN_STOCK)
        if total > 1:
            frappe.throw(_("Серійний номер „{0}“ уже на складі").format(serial_title(number)), frappe.ValidationError)


CONSIGNMENT_REGISTER = "Consignment Stock"
CONSIGNMENT_KEY_DIMENSIONS = (
    "organization",
    "kind",
    "state",
    "counterparty",
    "contract",
    "item",
    "item_variant",
    "batch",
)


def check_consignment(doc, movements):
    """Control of the register «Consignment Stock» (SKL-015): the quantity of a key is not below 0.

    The key is kind / state / counterparty / contract / item / variant / batch (and organization).
    The constant `allow_negative_stock` and the right «Negative Stock Poster» do not apply;
    the amount is not controlled. The expense rows of a key are summed; `x` in the message is
    the balance before the document.
    """
    from beeone_app.inventory import enums

    rows = (movements or {}).get(CONSIGNMENT_REGISTER) or []
    unposting = doc.docstatus == 2
    expenses = {}
    for row in rows:
        key = tuple((row.get(d) or None) for d in CONSIGNMENT_KEY_DIMENSIONS)
        qty = flt(row.get("qty"))
        if unposting:
            if qty > 0:
                expenses[key] = expenses.get(key, 0.0) + qty
        else:
            expenses.setdefault(key, 0.0)
            if qty < 0:
                expenses[key] += -qty

    for values, expense in expenses.items():
        if expense <= 0 and getattr(doc, "_action", None) == "submit":
            # a first posting that only receives cannot lower a balance (old negative data does not block it)
            continue
        key = dict(zip(CONSIGNMENT_KEY_DIMENSIONS, values, strict=True))
        filters = {d: v for d, v in key.items() if v}
        balance = core_balances.current_balance(
            CONSIGNMENT_REGISTER, filters=filters, lock=True, resources=["qty"]
        )
        exact = [
            r for r in balance if all((r.get(d) or None) == (key.get(d) or None) for d in CONSIGNMENT_KEY_DIMENSIONS)
        ]
        after = sum(flt(r.get("qty")) for r in exact)
        if after >= 0:
            continue
        item = frappe.db.get_value("Item", key["item"], "item_name") or key["item"]
        counterparty = (
            frappe.db.get_value("Counterparty", key["counterparty"], "counterparty_name") or key["counterparty"]
        )
        kind = _(enums.label("consignment_kind", key["kind"])) if key["kind"] else ""
        frappe.throw(
            _("Недостатньо комісійних запасів „{0}“ ({1}, {2}): потрібно {3}, є {4}").format(
                item, kind, counterparty, _number(expense), _number(after + expense)
            ),
            frappe.ValidationError,
        )
