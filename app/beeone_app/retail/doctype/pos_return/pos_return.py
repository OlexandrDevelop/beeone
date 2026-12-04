# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Return (ROZ-007): return by a receipt, structure, numbering and rights.

Single source of truth: docs/роздріб/повернення-по-чеку.md.
Totals, checks, fiscalization and movements belong to later tasks (ROZ-100…ROZ-116).

The cashier works only with the returns of the registers allowed to them by a User Permission on
POS Register; the manager and the other wide roles see all of them.
"""

import uuid

import frappe

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for
from beeone_app.retail.doctype.pos_receipt.pos_receipt import _own_registers, _own_registers_only
from beeone_app.retail.doctype.pos_return import pos_return_movements

DEFAULT_PREFIX = "ЧП"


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
    return "`tabPOS Return`.`pos_register` in ({})".format(", ".join(frappe.db.escape(r) for r in registers))


class POSReturn(HiveFirmDocument):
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

    def make_movements(self):
        return pos_return_movements.collect(self)

    def check_balances(self):
        pos_return_movements.check_balances(self, self._collect_movements())
