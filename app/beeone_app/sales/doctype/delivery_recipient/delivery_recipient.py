# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Delivery Recipient: the memory of the recipients (the last place and office). Personal data: only the roles with the right to
the waybill read it; «Анонімізувати» removes the name and the phone on the request of the person."""

import frappe
from frappe import _
from frappe.model.document import Document


class DeliveryRecipient(Document):
    def validate(self):
        from beeone_app.delivery.waybill import normalize_phone

        phone = normalize_phone(self.phone)
        if self.phone != "***" and not phone:
            frappe.throw(_("Телефон має бути у форматі 380XXXXXXXXX"))
        self.phone = phone or self.phone
        self.title = f"{self.last_name} {self.first_name}, {self.phone}"


@frappe.whitelist()
def anonymize(name):
    frappe.only_for("Адміністратор")
    frappe.db.set_value("Delivery Recipient", name, {
        "last_name": "***", "first_name": "***", "middle_name": None, "phone": "***", "title": "***",
        "provider_recipient_ref": None, "provider_contact_ref": None, "last_city": None, "last_warehouse": None,
    })
