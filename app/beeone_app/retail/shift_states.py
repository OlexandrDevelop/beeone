# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Shift states and commands (ROZ-052).

Source of truth: docs/роздріб/зміна.md, «Поведінка полів › Стан зміни».
The machine is in `beeone_app.retail.platform.STATUS_MACHINES`; provider calls are ROZ-053…ROZ-055.
"""

import frappe
from frappe import _

from beeone_app.retail.platform import STATUS_MACHINES

DOCTYPE = "POS Shift"
FIELD = "shift_state"
HEAD_ROLE = "Керівник"
CLOSE_COMMANDS = ("Закрити зміну", "Повторити закриття")

INVALID_TRANSITION = "Недозволений перехід стану зміни: {0} → {1}"
MANUAL_CHANGE = "Стан зміни змінюється лише командами"
NO_CLOSE_RIGHT = "У користувача немає права закривати зміну"


def _machine() -> dict:
    return STATUS_MACHINES[DOCTYPE]


def transition_allowed(from_state, to_state) -> bool:
    return (from_state, to_state) in _machine()["transitions"]


def commands(state) -> list:
    """Commands offered for a shift in the state."""
    return list(_machine()["commands"].get(state, []))


def can_close(shift, user=None) -> bool:
    """A cashier with `can_close_shift` on the shift's register, or the «Керівник»."""
    user = user or frappe.session.user
    if HEAD_ROLE in frappe.get_roles(user):
        return True
    if not shift.get("pos_register"):
        return False
    return bool(
        frappe.db.exists(
            "POS Register Cashier",
            {"parenttype": "POS Register", "parent": shift.pos_register, "user": user, "can_close_shift": 1},
        )
    )


def check_close_right(shift, user=None):
    if not can_close(shift, user):
        frappe.throw(_(NO_CLOSE_RIGHT))


def check_transition(shift, new_state, user=None):
    old = shift.get(FIELD)
    if not transition_allowed(old, new_state):
        frappe.throw(_(INVALID_TRANSITION).format(old, new_state))
    if new_state == "closing":
        check_close_right(shift, user)


def set_state(shift, new_state, user=None, save=True):
    """Move the shift to `new_state` by a command: check the transition and the right, then save."""
    check_transition(shift, new_state, user)
    shift.shift_state = new_state
    shift.flags.shift_state_command = True
    if save:
        shift.save()
    return shift


def check_manual_change(shift):
    """The field is changed by commands only (see `set_state`)."""
    if shift.is_new() or shift.flags.shift_state_command:
        return
    before = shift.get_doc_before_save()
    if before and before.get(FIELD) != shift.get(FIELD):
        frappe.throw(_(MANUAL_CHANGE))
