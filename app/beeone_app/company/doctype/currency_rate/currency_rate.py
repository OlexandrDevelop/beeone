# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Currency Rate: independent periodic information register (KOM-009)."""

import frappe
from frappe.model.document import Document


def ensure_register():
    """Ensure the platform Register document exists and is up to date for Currency Rate."""
    if not hasattr(frappe, "db") or not frappe.db:
        return
    if not frappe.db.exists("DocType", "Register"):
        return

    fields = [
        {"doctype": "Register Field", "fieldname": "currency", "role": "Dimension", "restrict_rows": 0},
        {"doctype": "Register Field", "fieldname": "rate", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "multiplicity", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "source", "role": "Attribute"},
        {"doctype": "Register Field", "fieldname": "loaded_at", "role": "Attribute"},
    ]

    if not frappe.db.exists("Register", "Currency Rate"):
        reg = frappe.get_doc({
            "doctype": "Register",
            "register_doctype": "Currency Rate",
            "register_kind": "Information: Periodic",
            "date_field": "rate_date",
            "registrar_field": None,
            "totals": "None",
            "fields": fields,
        })
        reg.flags.ignore_validate = True
        reg.insert(ignore_permissions=True)
    else:
        reg = frappe.get_doc("Register", "Currency Rate")
        reg.register_kind = "Information: Periodic"
        reg.date_field = "rate_date"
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


def on_doctype_update():
    try:
        frappe.db.add_unique("Currency Rate", ("currency", "rate_date"))
    except Exception:
        pass
    ensure_register()


after_doctype_insert = on_doctype_update


class CurrencyRate(Document):
    def on_update(self):
        try:
            from frappe.beeone.registers.meta import clear_cache
            clear_cache()
        except Exception:
            pass
        from beeone_app.company.doctype.currency_rate.calculated_rates import recalculate_dependents

        recalculate_dependents(self)

    def on_trash(self):
        from beeone_app.company.doctype.currency_rate.calculated_rates import remove_dependents

        remove_dependents(self)
