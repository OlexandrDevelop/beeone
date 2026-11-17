"""Single DocType with the constants and functional options of HiveFirm (KOM-010, KOM-101)."""

import frappe
from frappe import _
from frappe.model.document import Document

from hivefirm.company.settings import ADMIN_ROLE, clear_settings_cache

CHANGED_EVENT = "hivefirm_settings_changed"


class HiveFirmSettings(Document):
    def validate(self):
        # the change log is mandatory for the constants, also in test mode (where Frappe skips versions by default)
        self.flags.ignore_version = False
        if frappe.flags.in_install or frappe.flags.in_patch or frappe.flags.in_migrate:
            return
        if frappe.session.user == "Administrator" or ADMIN_ROLE in frappe.get_roles():
            return
        frappe.throw(_("Недостатньо прав для зміни налаштувань обліку"), frappe.ValidationError)

    def on_update(self):
        clear_settings_cache()
        before = self.get_doc_before_save()
        fields = [
            field.fieldname
            for field in self.meta.fields
            if field.fieldtype not in ("Section Break", "Column Break", "Tab Break")
            and (before is None or self.get(field.fieldname) != before.get(field.fieldname))
        ]
        frappe.publish_realtime(CHANGED_EVENT, {"fields": fields})
