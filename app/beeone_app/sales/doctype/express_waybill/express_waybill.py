# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Express Waybill («Експрес-накладна»): the document of a shipment by a delivery service (docs/доставка/експрес-накладна.md).

The life cycle is the field `state` (draft → created → in_transit → arrived → received …), led by the commands and the polling of the
statuses (beeone_app.delivery). The document is posted by the system when it becomes «Отримана»; only a waybill with cash on
delivery has movements (the debt of the service, the payment of the buyer). It never moves the stock, the revenue or the debt of
the buyer for the goods: the shipment does.
"""

import frappe
from frappe import _

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import next_number
from beeone_app.delivery import constants as k
from beeone_app.delivery import orders, settlement, waybill as service


def has_permission(doc, ptype=None, user=None, **kwargs):
    """«Менеджер з продажу» sees his own waybills (by the responsible employee), like the manager workplace; the others — by the
    rights of the role. Organizations are limited by the user permissions of the platform."""
    user = user or frappe.session.user
    if user == "Administrator" or not _own_only(user):
        return True
    return _employees(user) and doc.get("responsible") in _employees(user)


def _own_only(user):
    roles = set(frappe.get_roles(user))
    return "Менеджер з продажу" in roles and not (roles & {"Менеджер доставки", "Комірник", "Керівник", "Бухгалтер-обліковець", "Адміністратор", "System Manager"})


def _employees(user):
    if not frappe.get_meta("Employee").has_field("user"):
        return []
    return frappe.get_all("Employee", filters={"user": user}, pluck="name", ignore_permissions=True)


def permission_query_conditions(user=None):
    user = user or frappe.session.user
    if user == "Administrator" or not _own_only(user):
        return ""
    employees = _employees(user)
    if not employees:
        return "1=0"
    return "`tabExpress Waybill`.`responsible` in ({})".format(", ".join(frappe.db.escape(e) for e in employees))


class ExpressWaybill(BeeOneDocument):
    def autoname(self):
        number = next_number(self)
        name = f"{number}-{frappe.utils.getdate(self.posting_date).strftime('%y')}"
        self.name = name if not frappe.db.exists(self.doctype, name) else f"{name}-{frappe.generate_hash(length=4)}"

    def before_insert(self):
        self.state = self.state or k.DRAFT

    def validate(self):
        service.validate_waybill(self)

    def on_update(self):
        orders.refresh_for_waybill(self)

    def on_trash(self):
        # a waybill made in the emulator is demo or test data: the cleanup of the demo deletes it with its number
        if (self.number or self.state != k.DRAFT) and not self.emulated:
            frappe.throw(_("Видалити можна лише чернетку без номера НП"))
        if self.docstatus == 1:
            frappe.throw(_("Спочатку скасуйте проведення"))

    def check_permission(self, permtype="write", *args, **kwargs):
        if permtype == "delete" and self.docstatus == 1:
            frappe.throw(_("Спочатку скасуйте проведення"))
        return super().check_permission(permtype, *args, **kwargs)

    # ---- posting
    def before_submit(self):
        if self.get("deletion_mark"):
            frappe.throw(_("Документ позначено на видалення"))
        settlement.ensure_movement_registers()
        settlement.check_postable(self)

    def before_cancel(self):
        if self.bank_receipt:
            frappe.throw(_("Спочатку скасуйте проведення надходження {0}").format(self.bank_receipt))

    def make_movements(self):
        return {k.REGISTER: settlement.delivery_movements(self), "Customer Settlements": settlement.customer_movements(self)}
