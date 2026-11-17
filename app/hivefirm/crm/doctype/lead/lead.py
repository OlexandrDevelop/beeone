# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Контролер DocType «Lead» (CRM-006)."""

import frappe
from frappe import _
from frappe.model.naming import getseries
from frappe.utils import now_datetime

from hivefirm.core.catalog import HiveFirmCatalog


class Lead(HiveFirmCatalog):
    """DocType Lead — потенційний покупець до кваліфікації."""

    def before_insert(self):
        if not self.get("code"):
            self.code = getseries("HF-LD-", 5)
        if not self.get("created_on"):
            self.created_on = now_datetime()

    def validate(self):
        super().validate()
        self.lead_name = (self.get("lead_name") or "").strip()
        if not self.lead_name:
            frappe.throw(_("Lead Name is required"), title=_("Mandatory Field"))
