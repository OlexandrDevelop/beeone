# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Delivery Provider: the catalog of the delivery services (docs/доставка/служба-доставки.md). The predefined
`nova_poshta` is created by the migration (beeone_app.delivery.install), its code can not be changed or deleted."""

import frappe
from frappe import _
from frappe.model.document import Document

PREDEFINED = ("nova_poshta",)


class DeliveryProvider(Document):
    def validate(self):
        if not self.is_new() and self.name in PREDEFINED and self.has_value_changed("code"):
            frappe.throw(_("Код предвизначеної служби доставки змінювати не можна"))

    def on_trash(self):
        if self.name in PREDEFINED:
            frappe.throw(_("Предвизначену службу доставки видаляти не можна"))
