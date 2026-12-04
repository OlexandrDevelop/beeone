# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Returnable Packaging: accumulation register of returnable packaging at counterparties (VZR-031).

Our packaging at customers and suppliers' packaging at us: quantity and deposit amount by organization, direction,
counterparty, contract and item. Rows are written only by posting documents; the control of negative balances is
`beeone_app.settlements.packaging.check_packaging`.
"""

import frappe
from frappe import _
from frappe.model.document import Document

REGISTER = "Returnable Packaging"
WRITE_RIGHTS = {"write", "create", "delete", "submit", "cancel", "amend"}

INDEXES = {
    "returnable_packaging_counterparty": ["organization", "direction", "counterparty", "contract", "item"],
    "returnable_packaging_item": ["item"],
}


def ensure_register():
    """Ensure the platform Register document and the indexes exist and are up to date."""
    if not hasattr(frappe, "db") or not frappe.db:
        return
    if not frappe.db.exists("DocType", "Register"):
        return

    def dimension(fieldname, restrict=0):
        return {"doctype": "Register Field", "fieldname": fieldname, "role": "Dimension", "restrict_rows": restrict}

    values = {
        "register_kind": "Accumulation: Balance",
        "registrar_type_field": "registrar_type",
        "registrar_field": "registrar",
        "line_no_field": "line_no",
        "date_field": "posting_date",
        "time_field": "posting_time",
        # the dimension `direction` is the packaging direction, so the receipt / expense field is `movement`
        "direction_field": "movement",
        "totals": "Monthly turnovers + current balance",
    }
    fields = [
        dimension("organization", 1),
        dimension("direction"),
        dimension("counterparty"),
        dimension("contract"),
        dimension("item"),
        {"doctype": "Register Field", "fieldname": "quantity", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "amount", "role": "Resource"},
    ]
    control = [
        {"doctype": "Register Control Field", "fieldname": "quantity"},
        {"doctype": "Register Control Field", "fieldname": "amount"},
    ]

    if frappe.db.exists("Register", REGISTER):
        reg = frappe.get_doc("Register", REGISTER)
    else:
        reg = frappe.get_doc({"doctype": "Register", "register_doctype": REGISTER})
    reg.update(values)
    reg.set("fields", fields)
    reg.set("control_negative", control)
    reg.flags.ignore_validate = True
    reg.save(ignore_permissions=True)

    try:
        from frappe.beeone import db
        from frappe.beeone.registers.indexes import ensure_register_indexes

        ensure_register_indexes(reg)
        table = "tab" + REGISTER
        if db.table_exists(table):
            for tag, columns in INDEXES.items():
                db.ensure_columns_index(table, tag, columns)
    except Exception:
        frappe.log_error(f"{REGISTER}: indexes were not created")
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


class ReturnablePackaging(Document):
    def before_insert(self):
        # the register is written by posting (record sets), which does not go through the document insert
        frappe.throw(_("Регістр „Зворотна тара“ змінюють лише документи проведення"), frappe.PermissionError)
