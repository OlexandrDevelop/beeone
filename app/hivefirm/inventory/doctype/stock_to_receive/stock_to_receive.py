# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Stock To Receive: stock expected under documents awaiting receipt (SKL-008). Rows are written only by posting documents."""

import frappe
from frappe import _
from frappe.model.document import Document

REGISTER = "Stock To Receive"
WRITE_RIGHTS = {"write", "create", "delete", "submit", "cancel", "amend"}
BASIS_DOCUMENT_TYPES = ("Purchase Receipt", "Stock Transfer", "Customer Return", "Stock Surplus")


def ensure_register():
    """Ensure the platform Register document exists and is up to date for Stock To Receive."""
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
        "direction_field": "direction",
        "totals": "Monthly turnovers + current balance",
    }
    fields = [
        dimension("organization", 1),
        dimension("warehouse", 1),
        dimension("basis_document_type"),
        dimension("basis_document"),
        dimension("item"),
        dimension("item_variant"),
        dimension("batch"),
        {"doctype": "Register Field", "fieldname": "qty", "role": "Resource"},
    ]
    control = [{"doctype": "Register Control Field", "fieldname": "qty"}]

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
            db.ensure_columns_index(table, "warehouse_basis", ["warehouse", "basis_document"])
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
    """Nobody changes the register by hand; rows are limited by the allowed organizations and warehouses."""
    if ptype in WRITE_RIGHTS:
        return False
    from frappe.beeone.registers.rights import has_row_access

    return has_row_access(doc, user, REGISTER)


def permission_query_conditions(user=None):
    from frappe.beeone.registers.rights import query_conditions

    return query_conditions(REGISTER, user)


class StockToReceive(Document):
    def validate(self):
        if self.basis_document_type and self.basis_document_type not in BASIS_DOCUMENT_TYPES:
            frappe.throw(
                _("Документ-підстава „{0}“ не може бути в регістрі „Запаси до отримання“").format(
                    self.basis_document_type
                )
            )

    def before_insert(self):
        # the register is written by posting (record sets), which does not go through the document insert
        frappe.throw(_("Регістр „Запаси до отримання“ змінюють лише документи проведення"), frappe.PermissionError)
