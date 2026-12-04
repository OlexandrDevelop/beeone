# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Form behaviour of POS Shift: filling on open, opening cash, cash totals (ROZ-050).

Single source of truth: docs/роздріб/зміна.md (Підсумки документа; Поведінка полів › Шапка).
"""

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.core.forms import on_change, on_copy, on_create, recalculate_totals, totals
from beeone_app.retail.balances import REGISTER

DOCTYPE = "POS Shift"
CURRENCY = "UAH"
COPY_FORBIDDEN = "Зміну не можна скопіювати"


def _single_user_register(user):
    """The only register the user is attached to as a cashier (not deleted, no open shift); None otherwise."""
    parents = frappe.get_all(
        "POS Register Cashier", filters={"parenttype": "POS Register", "user": user}, pluck="parent"
    )
    available = []
    for name in dict.fromkeys(parents):
        if frappe.db.get_value("POS Register", name, "deletion_mark"):
            continue
        if frappe.db.exists("POS Shift", {"pos_register": name, "shift_state": ["in", ["open", "closing", "close_error"]]}):
            continue
        available.append(name)
    return available[0] if len(available) == 1 else None


def register_cash_balance(organization, pos_register):
    """The balance of the register «Гроші в касах РРО» by (organization, register, UAH) now."""
    from beeone_app.core import balances as core_balances

    filters = {"organization": organization, "pos_register": pos_register, "currency": CURRENCY}
    rows = core_balances.current_balance(REGISTER, filters=filters, resources=["amount"])
    return round(sum(flt(r.get("amount")) for r in rows or []), 2)


@on_create(DOCTYPE)
def on_create_shift(doc):
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.cashier = frappe.session.user
    doc.shift_state = "open"
    doc.fiscal_mode = "online"
    doc.pos_register = _single_user_register(frappe.session.user)
    if doc.pos_register:
        fill_from_register(doc)
    recalculate_totals(doc)


@on_copy(DOCTYPE)
def on_copy_shift(doc, source):
    frappe.throw(_(COPY_FORBIDDEN))


def fill_from_register(doc):
    """Organization, store and the opening cash of the register; empty when the register is not set."""
    if not doc.get("pos_register"):
        doc.organization = None
        doc.store = None
        doc.opening_cash = 0
        return
    values = frappe.db.get_value("POS Register", doc.pos_register, ["organization", "store"], as_dict=True) or {}
    doc.organization = values.get("organization")
    doc.store = values.get("store")
    doc.opening_cash = register_cash_balance(doc.organization, doc.pos_register)


@on_change(DOCTYPE, "pos_register")
def on_change_pos_register(doc, row=None):
    fill_from_register(doc)
    recalculate_totals(doc)


@totals(DOCTYPE)
def calculate_totals(doc):
    doc.expected_cash = round(
        flt(doc.get("opening_cash"))
        + flt(doc.get("sell_cash"))
        - flt(doc.get("return_cash"))
        + flt(doc.get("service_in"))
        - flt(doc.get("service_out")),
        2,
    )
    counted = doc.get("counted_cash")
    if counted is None or counted == "":
        doc.cash_difference = 0
    else:
        doc.cash_difference = round(flt(counted) - doc.expected_cash, 2)


def prepare_close(doc):
    """Closing starts with the counted cash equal to the expected cash."""
    recalculate_totals(doc)
    doc.counted_cash = doc.expected_cash
    recalculate_totals(doc)


def _recalculate(doc, row=None):
    recalculate_totals(doc)


for _fieldname in (
    "counted_cash",
    "sell_cash",
    "sell_card",
    "return_cash",
    "return_card",
    "service_in",
    "service_out",
    "receipts_count",
    "returns_count",
    "opening_cash",
):
    on_change(DOCTYPE, _fieldname)(_recalculate)
