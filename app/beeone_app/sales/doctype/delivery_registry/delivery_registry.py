# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Delivery Registry: the registry of the shipments for the courier (docs/доставка/робоче-місце-відправки.md). Not posted."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from beeone_app.core.numbering import next_number


class DeliveryRegistry(Document):
    def autoname(self):
        number = next_number(self)
        name = f"{number}-{frappe.utils.getdate(self.posting_date).strftime('%y')}"
        self.name = name if not frappe.db.exists(self.doctype, name) else f"{name}-{frappe.generate_hash(length=4)}"

    def validate(self):
        if not self.is_new():
            before = self.get_doc_before_save()
            if before is not None and before.state == "handed_over" and self.state == "handed_over" and not self.flags.get("system_update"):
                if [r.waybill for r in before.waybills] != [r.waybill for r in self.waybills]:
                    frappe.throw(_("Реєстр передано кур'єру"))
        self.waybills_count = len(self.waybills)
        self.seats_count = sum(int(r.seats or 0) for r in self.waybills)
        self.weight = round(sum(flt(r.weight) for r in self.waybills), 3)
        for row in self.waybills:
            data = frappe.db.get_value("Express Waybill", row.waybill, ["setting", "number", "state"], as_dict=True)
            if data and data.setting != self.setting:
                frappe.throw(_("Реєстр містить ЕН іншого налаштування служби"))
