# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Контролер DocType «Lead» (CRM-006, CRM-014)."""

import frappe
from frappe import _
from frappe.model.naming import getseries
from frappe.utils import now_datetime

from hivefirm.core.catalog import HiveFirmCatalog
from hivefirm.counterparties import contact_info as ci

OWNER_TYPE = "lead"
# main field -> (kind, type) of its Contact Info row
MAIN_CONTACTS = {
    "main_phone": ("work_phone", "phone"),
    "main_email": ("email", "email"),
}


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
        if not self.get("is_company"):
            self.contact_name = ""

    def onload(self):
        """The register is the only storage: show its first phone and e-mail."""
        for field, value in self._registry_values().items():
            self.set(field, value)

    def on_update(self):
        self._sync_contacts()

    def on_trash(self):
        frappe.db.delete("Contact Info", {"owner_type": OWNER_TYPE, "owner": self.name})

    def _rows(self, type_):
        return frappe.get_all(
            "Contact Info",
            filters={"owner_type": OWNER_TYPE, "owner": self.name, "type": type_},
            fields=["name", "presentation"],
            order_by="line_no asc",
            limit_page_length=1,
        )

    def _registry_values(self):
        values = {}
        for field, (_kind, type_) in MAIN_CONTACTS.items():
            rows = self._rows(type_)
            values[field] = rows[0].presentation if rows else ""
        return values

    def _sync_contacts(self):
        """Write main_phone / main_email into the register (after the lead is saved)."""
        for field, (kind, type_) in MAIN_CONTACTS.items():
            value = (self.get(field) or "").strip()
            if not value:
                # an empty column means "not edited": the register is not touched
                continue
            rows = self._rows(type_)
            digits = ci.phone_digits({"type": type_, "presentation": value}) if type_ == "phone" else ""
            if type_ == "email":
                value = value.lower()
            if rows:
                frappe.db.set_value(
                    "Contact Info", rows[0].name,
                    {"presentation": value, "phone_digits": digits},
                )
            else:
                frappe.get_doc({
                    "doctype": "Contact Info",
                    "owner_type": OWNER_TYPE,
                    "owner": self.name,
                    "line_no": ci.next_line_no(OWNER_TYPE, self.name),
                    "kind": kind,
                    "type": type_,
                    "presentation": value,
                    "phone_digits": digits,
                }).insert(ignore_permissions=True)
            # no second primary storage: the Lead column stays empty
            frappe.db.set_value(self.doctype, self.name, field, "", update_modified=False)
