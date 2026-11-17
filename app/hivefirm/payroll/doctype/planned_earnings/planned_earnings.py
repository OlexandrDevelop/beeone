# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the independent periodic information register Planned Earnings (ZAR-034).

Single source of truth: docs/зарплата/планові-нарахування.md. The form behaviour and the checks of the fields
belong to ZAR-035 and ZAR-036.
"""

import frappe
from frappe.model.document import Document


def ensure_register():
    """Ensure the platform Register document and the unique (employee, earning_kind, period) index exist."""
    if not hasattr(frappe, "db") or not frappe.db:
        return
    if not frappe.db.exists("DocType", "Register"):
        return

    fields = [
        {"doctype": "Register Field", "fieldname": "employee", "role": "Dimension"},
        {"doctype": "Register Field", "fieldname": "earning_kind", "role": "Dimension"},
        {"doctype": "Register Field", "fieldname": "is_active", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "amount", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "percent", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "cost_department", "role": "Attribute"},
        {"doctype": "Register Field", "fieldname": "business_line", "role": "Attribute"},
        {"doctype": "Register Field", "fieldname": "income_expense_item", "role": "Attribute"},
    ]
    values = {
        "register_kind": "Information: Periodic",
        "date_field": "period",
        "registrar_field": None,
        "totals": "None",
    }

    if not frappe.db.exists("Register", "Planned Earnings"):
        reg = frappe.get_doc(
            {"doctype": "Register", "register_doctype": "Planned Earnings", **values, "fields": fields}
        )
        reg.flags.ignore_validate = True
        reg.insert(ignore_permissions=True)
    else:
        reg = frappe.get_doc("Register", "Planned Earnings")
        reg.update(values)
        reg.set("fields", fields)
        reg.flags.ignore_validate = True
        reg.save(ignore_permissions=True)

    _ensure_indexes(reg)
    _clear_register_cache()


def _ensure_indexes(reg):
    if frappe.db.table_exists("Planned Earnings"):
        frappe.db.sql_ddl(
            'CREATE UNIQUE INDEX IF NOT EXISTS "idx_planned_earnings_employee_kind_period" '
            'ON "tabPlanned Earnings" ("employee", "earning_kind", "period")'
        )
    try:
        from frappe.beeone.registers.indexes import ensure_register_indexes

        ensure_register_indexes(reg)
    except Exception:
        pass


def _clear_register_cache():
    try:
        from frappe.beeone.registers.meta import clear_cache

        clear_cache()
    except Exception:
        pass


def after_doctype_insert():
    ensure_register()


def on_doctype_update():
    ensure_register()


class PlannedEarnings(Document):
    def on_doctype_update(self):
        ensure_register()
