# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Event Log (ROZ-300): the journal of the cashier workplace, the cash program and the fiscal device.

Single source of truth: docs/роздріб/журнал-дій-каси.md. The records are only added (beeone_app.retail.pos_log); nobody
changes or deletes them except the daily cleanup of the records older than the retention (ROZ-301).
"""

import frappe
from frappe.model.document import Document

IMMUTABLE = "Записи журналу дій каси не змінюються"


class POSEventLog(Document):
    def validate(self):
        if not self.is_new() and not self.flags.get("pos_log_system"):
            frappe.throw(IMMUTABLE)

    def on_trash(self):
        if not self.flags.get("pos_log_retention"):
            frappe.throw(IMMUTABLE)


def on_doctype_update():
    frappe.db.add_index("POS Event Log", ["pos_register", "server_time"])
    frappe.db.add_index("POS Event Log", ["session_id", "seq"])
    frappe.db.add_index("POS Event Log", ["user", "server_time"])
    frappe.db.add_index("POS Event Log", ["level", "server_time"])
