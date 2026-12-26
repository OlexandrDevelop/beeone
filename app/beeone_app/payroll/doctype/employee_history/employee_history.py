# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the periodic information register Employee History (ZAR-013).

Single source of truth: docs/зарплата/кадрові-дані.md. The register is subordinate to a registrar; the registrar
document (Hire Transfer Dismissal) and the work schedule resource belong to ZAR-016 and ZAR-018.
"""

import frappe
from frappe.model.document import Document


def ensure_register():
    """Ensure the platform Register document and the unique (employee, period) index exist."""
    if not hasattr(frappe, "db") or not frappe.db:
        return
    if not frappe.db.exists("DocType", "Register"):
        return

    fields = [
        {"doctype": "Register Field", "fieldname": "employee", "role": "Dimension"},
        {"doctype": "Register Field", "fieldname": "is_working", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "department", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "position", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "employment_type", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "work_schedule", "role": "Resource"},
    ]
    values = {
        "register_kind": "Information: Periodic",
        "date_field": "period",
        # the period is the date of the hire / transfer of the row, not the date of the document (T-3122)
        "own_date": 1,
        "registrar_field": "registrar",
        "totals": "None",
    }

    if not frappe.db.exists("Register", "Employee History"):
        reg = frappe.get_doc(
            {"doctype": "Register", "register_doctype": "Employee History", **values, "fields": fields}
        )
        reg.flags.ignore_validate = True
        reg.insert(ignore_permissions=True)
    else:
        reg = frappe.get_doc("Register", "Employee History")
        reg.update(values)
        reg.set("fields", fields)
        reg.flags.ignore_validate = True
        reg.save(ignore_permissions=True)

    _ensure_indexes(reg)
    _clear_register_cache()


def _ensure_indexes(reg):
    if frappe.db.table_exists("Employee History"):
        frappe.db.sql_ddl(
            'CREATE UNIQUE INDEX IF NOT EXISTS "idx_employee_history_employee_period" '
            'ON "tabEmployee History" ("employee", "period")'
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


class EmployeeHistory(Document):
    def on_doctype_update(self):
        ensure_register()
