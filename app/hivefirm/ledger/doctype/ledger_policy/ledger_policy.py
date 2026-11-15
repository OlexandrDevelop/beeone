# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate


def ensure_register():
    """Ensure platform Register document exists and is up to date for Ledger Policy."""
    if not hasattr(frappe, "db") or not frappe.db:
        return
    if not frappe.db.exists("DocType", "Register"):
        return

    fields = [
        {"doctype": "Register Field", "fieldname": "organization", "role": "Dimension", "restrict_rows": 1},
        {"doctype": "Register Field", "fieldname": "ledger_enabled", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "statement_form", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "result_closing_period", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "comment", "role": "Attribute"},
    ]

    if not frappe.db.exists("Register", "Ledger Policy"):
        reg = frappe.get_doc({
            "doctype": "Register",
            "register_doctype": "Ledger Policy",
            "register_kind": "Information: Periodic",
            "date_field": "period",
            "registrar_field": None,
            "totals": "None",
            "fields": fields,
        })
        reg.flags.ignore_validate = True
        reg.insert(ignore_permissions=True)
    else:
        reg = frappe.get_doc("Register", "Ledger Policy")
        reg.register_kind = "Information: Periodic"
        reg.date_field = "period"
        reg.registrar_field = None
        reg.totals = "None"
        reg.set("fields", fields)
        reg.flags.ignore_validate = True
        reg.save(ignore_permissions=True)

    try:
        from frappe.beeone.registers.indexes import ensure_register_indexes
        ensure_register_indexes(reg)
    except Exception:
        pass
    try:
        from frappe.beeone.registers.meta import clear_cache
        clear_cache()
    except Exception:
        pass


def after_doctype_insert():
    try:
        frappe.db.add_unique("Ledger Policy", ("organization", "period"))
    except Exception:
        pass
    ensure_register()


class LedgerPolicy(Document):
    def load_from_db(self):
        if not self.flags.ignore_permissions and frappe.session.user != "Administrator":
            if not frappe.has_permission(self.doctype, "read", doc=self):
                frappe.throw(_("No permission to read {0}").format(self.name), frappe.PermissionError)
        return super().load_from_db()

    def on_doctype_update(self):
        try:
            frappe.db.add_unique("Ledger Policy", ("organization", "period"))
        except Exception:
            pass
        ensure_register()

    def validate(self):
        if self.period:
            d = getdate(self.period)
            self.period = d.replace(day=1)

        if self.organization and self.period:
            duplicate = frappe.db.exists(
                "Ledger Policy",
                {
                    "organization": self.organization,
                    "period": self.period,
                    "name": ["!=", self.name],
                },
            )
            if duplicate:
                frappe.throw(
                    _("For organization '{0}' policy effective from {1} already exists").format(
                        self.organization, self.period
                    ),
                    frappe.DuplicateEntryError,
                )

    def on_update(self):
        if hasattr(frappe.local, "ledger_policy_cache"):
            delattr(frappe.local, "ledger_policy_cache")
        try:
            from frappe.beeone.registers.meta import clear_cache
            clear_cache()
        except Exception:
            pass

    def on_trash(self):
        if hasattr(frappe.local, "ledger_policy_cache"):
            delattr(frappe.local, "ledger_policy_cache")
        try:
            from frappe.beeone.registers.meta import clear_cache
            clear_cache()
        except Exception:
            pass
