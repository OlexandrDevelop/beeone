# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Budget Settlement: balance register of accrued and paid taxes and contributions (ZVT-005).

Single source of truth: docs/звітність/регістр-розрахунки-з-бюджетом.md. Rows are written only by registrars.
"""

import frappe
from frappe import _
from frappe.model.document import Document

REGISTER = "Budget Settlement"
WRITE_RIGHTS = {"write", "create", "delete", "submit", "cancel", "amend"}


def ensure_register():
    """Ensure the platform Register document and the indexes exist and are up to date."""
    if not hasattr(frappe, "db") or not frappe.db:
        return
    if not frappe.db.exists("DocType", "Register"):
        return

    def field(fieldname, role, restrict=0):
        return {"doctype": "Register Field", "fieldname": fieldname, "role": role, "restrict_rows": restrict}

    values = {
        "register_kind": "Accumulation: Balance",
        "registrar_type_field": "source_document_type",
        "registrar_field": "source_document",
        "line_no_field": "line_no",
        "date_field": "posting_date",
        "time_field": "posting_time",
        "direction_field": "direction",
        "totals": "Monthly turnovers + current balance",
    }
    fields = [
        field("organization", "Dimension", 1),
        field("charge_kind", "Dimension"),
        field("tax_period", "Dimension"),
        field("source_document", "Dimension"),
        field("accrued", "Resource"),
        field("paid", "Resource"),
        field("payment_deadline", "Attribute"),
    ]

    if frappe.db.exists("Register", REGISTER):
        reg = frappe.get_doc("Register", REGISTER)
    else:
        reg = frappe.get_doc({"doctype": "Register", "register_doctype": REGISTER})
    reg.update(values)
    reg.set("fields", fields)
    reg.set("control_negative", [])
    reg.flags.ignore_validate = True
    reg.save(ignore_permissions=True)

    try:
        from frappe.beeone import db
        from frappe.beeone.registers.indexes import ensure_register_indexes

        ensure_register_indexes(reg)
        table = "tab" + REGISTER
        if db.table_exists(table):
            db.ensure_columns_index(table, "budget_settlement_period", ["organization", "charge_kind", "tax_period"])
    except Exception:
        frappe.log_error("Budget Settlement: indexes were not created")
    try:
        from frappe.beeone.registers.meta import clear_cache

        clear_cache()
    except Exception:
        pass


def on_doctype_update():
    ensure_register()


after_doctype_insert = on_doctype_update


def has_permission(doc, ptype=None, user=None, **kwargs):
    """Nobody changes the register by hand; rows are limited by the allowed organizations."""
    if ptype in WRITE_RIGHTS:
        return False
    from frappe.beeone.registers.rights import has_row_access

    return has_row_access(doc, user, REGISTER)


def permission_query_conditions(user=None):
    from frappe.beeone.registers.rights import query_conditions

    return query_conditions(REGISTER, user)


class BudgetSettlement(Document):
    _doc_before_save = None  # validated unsaved by the registrar path (_validate before posting)

    def before_insert(self):
        # the register is written by posting (record sets), which does not go through the document insert
        frappe.throw(_("Регістр „Розрахунки з бюджетом“ змінюють лише документи проведення"), frappe.PermissionError)
