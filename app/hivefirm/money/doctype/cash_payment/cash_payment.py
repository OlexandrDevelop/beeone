# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Cash Payment document, «Видаток з каси» (GRO-011): structure, numbering, rights.

Field behaviour, checks, movements and states are added by GRO-120…GRO-136.

The cashier works only with the documents of the cash box where they are the cashier: `Cash Box.cashier`
is the employee whose `Employee.user` is the session user. Frappe has no role inheritance, so the user is
restricted only when the cashier role is the only role that gives rights on the document.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ВКО"
CASHIER_ROLE = "Касир"
# the roles that see the documents of every cash box
WIDE_ROLES = {"Бухгалтер-обліковець", "Керівник", "Менеджер з продажу", "System Manager"}


def _own_box_only(user) -> bool:
    user = user or frappe.session.user
    if user == "Administrator":
        return False
    roles = set(frappe.get_roles(user))
    return CASHIER_ROLE in roles and not (roles & WIDE_ROLES)


def _own_boxes(user) -> list[str]:
    return frappe.get_all(
        "Cash Box",
        filters={"cashier": ["in", frappe.get_all("Employee", filters={"user": user}, pluck="name", ignore_permissions=True) or [""]]},
        pluck="name",
        ignore_permissions=True,
    )


def has_permission(doc, ptype=None, user=None, **kwargs):
    user = user or frappe.session.user
    if not _own_box_only(user):
        return True
    return bool(doc.get("cash_box")) and doc.get("cash_box") in _own_boxes(user)


def permission_query_conditions(user=None):
    user = user or frappe.session.user
    if not _own_box_only(user):
        return ""
    boxes = _own_boxes(user)
    if not boxes:
        return "1=0"
    return "`tabCash Payment`.`cash_box` in ({})".format(", ".join(frappe.db.escape(box) for box in boxes))


class CashPayment(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        self.check_rate()

    def check_rate(self):
        """А1: a foreign currency needs a rate on or before the document date."""
        from hivefirm.company.settings import get_setting
        from hivefirm.money.doctype.cash_payment.cash_payment_form import get_rate

        if not get_setting("accounting_currency"):
            return
        if self.currency and not get_rate(self.currency, self.posting_date or frappe.utils.today()):
            date = str(self.posting_date or frappe.utils.today())[:10]
            frappe.throw(f"Не задано курс валюти {self.currency} на {date}")

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def make_movements(self):
        return {}
