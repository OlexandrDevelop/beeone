# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Delivery Settlements: accumulation register of the cash on delivery held by delivery services (docs/доставка/гроші-і-проводки.md).
Rows are written only by posting documents (the express waybill and «Надходження на рахунок» «Від служби доставки»)."""

import frappe
from frappe import _
from frappe.model.document import Document

REGISTER = "Delivery Settlements"
WRITE_RIGHTS = {"write", "create", "delete", "submit", "cancel", "amend"}


def ensure_register():
    from beeone_app.delivery.settlement import ensure_register as ensure

    ensure()


def on_doctype_update():
    ensure_register()


after_doctype_insert = on_doctype_update


def has_permission(doc, ptype=None, user=None, **kwargs):
    """Nobody changes the register by hand; rows are limited by the allowed organizations."""
    if ptype in WRITE_RIGHTS:
        return False
    from frappe.beeone.registers.rights import has_row_access

    return has_row_access(doc, user, REGISTER)


def permission_query_conditions(user=None):
    from frappe.beeone.registers.rights import query_conditions

    return query_conditions(REGISTER, user)


class DeliverySettlements(Document):
    def before_insert(self):
        frappe.throw(_("Регістр „Розрахунки зі службами доставки“ змінюють лише документи проведення"), frappe.PermissionError)
