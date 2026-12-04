# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Retail Sales Report Doc (ROZ-009): retail sales report, structure, numbering and rights.

Single source of truth: docs/роздріб/звіт-про-роздрібні-продажі.md.
Behaviour, checks, creation from a shift, movements and printing belong to ROZ-150…ROZ-162.

An automated report is created by the system when a shift is closed; the cashier only reads
the reports of the registers allowed to them by a User Permission on POS Register.
"""

import frappe

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for
from beeone_app.retail.doctype.pos_receipt.pos_receipt import _own_registers, _own_registers_only
from beeone_app.retail.doctype.retail_sales_report import retail_sales_report_movements

DEFAULT_PREFIX = "ЗР"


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
    return "`tabRetail Sales Report Doc`.`pos_register` in ({})".format(
        ", ".join(frappe.db.escape(r) for r in registers)
    )


class RetailSalesReportDoc(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def make_movements(self):
        return retail_sales_report_movements.make_movements(self)
