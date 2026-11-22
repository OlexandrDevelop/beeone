# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Page POS Workplace (ROZ-011): access and initial state of the cashier workplace.

Single source of truth: docs/роздріб/робоче-місце-касира.md.
The page keeps no data of its own; scanning, basket, payment and commands are ROZ-300…ROZ-307.
"""

from __future__ import annotations

import frappe
from frappe import _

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


@frappe.whitelist()
def get_state(pos_register=None) -> dict:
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
