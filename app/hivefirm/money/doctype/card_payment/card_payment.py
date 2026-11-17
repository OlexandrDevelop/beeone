# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Card Payment document, «Операція з платіжною карткою» (GRO-015): structure, numbering, rights.

Field behaviour, checks, movements and states are added by GRO-215…GRO-226.

The cashier works only with the documents of their own retail point: the retail point of the
acquiring contract (`Acquiring Terminal.retail_point`) must be the unit in the cashier's `User Default`
(warehouse). Frappe has no role inheritance, so the user is restricted only when the cashier role is the
only role that gives rights on the document.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ОК"
CASHIER_ROLE = "Касир"
# the roles that see the documents of every retail point
WIDE_ROLES = {"Бухгалтер-обліковець", "Керівник", "Менеджер з продажу", "System Manager"}


def _own_point_only(user) -> bool:
    user = user or frappe.session.user
    if user == "Administrator":
        return False
    roles = set(frappe.get_roles(user))
    return CASHIER_ROLE in roles and not (roles & WIDE_ROLES)


def _own_terminals(user) -> list[str]:
    point = frappe.db.get_value("User Default", {"user": user}, "warehouse")
    if not point:
        return []
    return frappe.get_all("Acquiring Terminal", filters={"retail_point": point}, pluck="name", ignore_permissions=True)


def has_permission(doc, ptype=None, user=None, **kwargs):
    user = user or frappe.session.user
    if not _own_point_only(user):
        return True
    return bool(doc.get("acquiring_terminal")) and doc.get("acquiring_terminal") in _own_terminals(user)


def permission_query_conditions(user=None):
    user = user or frappe.session.user
    if not _own_point_only(user):
        return ""
    terminals = _own_terminals(user)
    if not terminals:
        return "1=0"
    return "`tabCard Payment`.`acquiring_terminal` in ({})".format(", ".join(frappe.db.escape(t) for t in terminals))


class CardPayment(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def make_movements(self):
        return {}
