"""Single DocType with the constants and functional options of HiveFirm (KOM-010)."""

from frappe.model.document import Document

from hivefirm.company.settings import clear_settings_cache


class HiveFirmSettings(Document):
    def on_update(self):
        clear_settings_cache()
