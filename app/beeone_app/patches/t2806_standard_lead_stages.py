# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Standard open lead stages «Кваліфікація», «Комерційна пропозиція», «Переговори» on an existing site (T-2806).

Only missing stages are added (by title) and only when the funnel has no open stage besides «Новий»; a client's own
stages are not changed. Idempotent: after the first run the funnel has open stages, so a rerun adds nothing.
"""

import frappe

from beeone_app.crm.setup.lead_stages import ensure_predefined_stages


def execute():
    frappe.reload_doc("crm", "doctype", "lead_stage")
    ensure_predefined_stages()
    frappe.db.commit()
