# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""A3: a done event or task of a lead registers the lead's activity."""

from beeone_app.crm.doctype.lead.lead import register_activity


def on_event_update(doc, method=None):
    if doc.get("lead") and doc.get("state") == "done":
        register_activity(doc.lead)
