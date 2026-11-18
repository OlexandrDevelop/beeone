# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Receipt (ROZ-006): retail receipt, structure, numbering and rights.

Single source of truth: docs/роздріб/чек.md.
Totals (ROZ-070), checks, fiscalization and movements belong to later tasks.

The cashier works only with the receipts of the registers allowed to them by a User Permission on
POS Register. Frappe has no role inheritance, so the user is restricted only when the cashier role is
the only role that gives rights on the document.
"""

import uuid

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.forms import recalculate_totals
from hivefirm.core.numbering import name_for
from hivefirm.retail import receipt_states

DEFAULT_PREFIX = "Ч"
CASHIER_ROLE = "Касир"
# the roles that see the receipts of every register
WIDE_ROLES = {"Адміністратор", "Бухгалтер-обліковець", "Керівник", "System Manager"}


def _own_registers_only(user) -> bool:
    user = user or frappe.session.user
    if user == "Administrator":
        return False
    roles = set(frappe.get_roles(user))
    return CASHIER_ROLE in roles and not (roles & WIDE_ROLES)


def _own_registers(user) -> list[str]:
    return frappe.get_all(
        "User Permission",
        filters={"user": user, "allow": "POS Register"},
        pluck="for_value",
        ignore_permissions=True,
    )


def has_permission(doc, ptype=None, user=None, **kwargs):
    user = user or frappe.session.user
    if not _own_registers_only(user):
        return True
    return bool(doc.get("pos_register")) and doc.get("pos_register") in _own_registers(user)


def permission_query_conditions(user=None):
    user = user or frappe.session.user
    if not _own_registers_only(user):
        return ""
    registers = _own_registers(user)
    if not registers:
        return "1=0"
    return "`tabPOS Receipt`.`pos_register` in ({})".format(", ".join(frappe.db.escape(r) for r in registers))


class POSReceipt(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def before_validate(self):
        if not self.receipt_uid:
            self.receipt_uid = str(uuid.uuid4())
        if not self.receipt_status:
            self.receipt_status = "draft"
        if not self.fiscal_mode:
            self.fiscal_mode = "online"
        if self.amount_includes_vat is None:
            self.amount_includes_vat = 1

    def validate(self):
        receipt_states.check_manual_change(self)
        # ROZ-073: the totals are recomputed on the server at every save
        recalculate_totals(self)

    def make_movements(self):
        return {}
