# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE
"""Server-owned installation; administrators may only irreversibly revoke it."""
import frappe
from frappe import _
from frappe.model.document import Document


class POSAgent(Document):
    def validate(self):
        from beeone_app.retail.agent import SERVER_WRITE
        if SERVER_WRITE.get():
            return
        before = self.get_doc_before_save()
        # The hash is excluded from API serialization; preserve it on a desk save.
        if before and not self.get("key_hash"):
            self.key_hash = before.key_hash
        if not before or any(self.get(df.fieldname) != before.get(df.fieldname) for df in self.meta.fields if df.fieldname != "revoked"):
            frappe.throw(_("Запис програми каси змінює лише сервер"), frappe.PermissionError)
        if before.revoked and not self.revoked:
            frappe.throw(_("Відкликану програму каси неможливо поновити"), frappe.PermissionError)

    def on_update(self):
        before = self.get_doc_before_save()
        if before and self.revoked and not before.revoked:
            from beeone_app.retail.pos_log import log_event
            log_event("agent.revoke", pos_register=self.pos_register, data={"agent_id": self.agent_id})

    def on_trash(self):
        frappe.throw(_("Програму каси можна лише відкликати"), frappe.PermissionError)

    def as_dict(self, *args, **kwargs):
        data = super().as_dict(*args, **kwargs)
        data.pop("key_hash", None)
        return data
