# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""A3: a done event or task of a lead registers the lead's activity."""

import frappe
from frappe.utils import now_datetime

from beeone_app.crm.doctype.lead.lead import register_activity


def on_event_update(doc, method=None):
    if not (doc.get("lead") and doc.get("state") == "done"):
        return
    if doc.flags.get("lead_capture"):
        # T-2795: a repeated request of a lead only refreshes «Остання активність»; the manager has not worked yet
        frappe.db.set_value("Lead", doc.lead, "last_activity", now_datetime(), update_modified=False)
        return
    register_activity(doc.lead)
