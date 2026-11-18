# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Resource Load Register: accumulation (turnover) register of planned resource load (ROB-006). Rows are written only by posting documents."""

import frappe
from frappe import _
from frappe.model.document import Document

REGISTER = "Resource Load Register"
WRITE_RIGHTS = {"write", "create", "delete", "submit", "cancel", "amend"}


def ensure_register():
    """Ensure the platform Register document and the indexes exist and are up to date."""
    if not hasattr(frappe, "db") or not frappe.db:
        return
    if not frappe.db.exists("DocType", "Register"):
        return

    def dimension(fieldname, restrict=0):
        return {"doctype": "Register Field", "fieldname": fieldname, "role": "Dimension", "restrict_rows": restrict}

    values = {
        "register_kind": "Accumulation: Turnover",
        "registrar_type_field": "registrar_type",
        "registrar_field": "registrar",
        "line_no_field": "line_no",
        "date_field": "posting_date",
        "time_field": "posting_time",
        "direction_field": "direction",
        # the platform has no daily totals: monthly turnovers are the closest option
        "totals": "Monthly turnovers",
    }
    fields = [
        dimension("organization", 1),
        dimension("enterprise_resource"),
        dimension("employee"),
        dimension("load_kind"),
        dimension("customer_order"),
        dimension("start"),
        dimension("end"),
        {"doctype": "Register Field", "fieldname": "hours", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "slots", "role": "Resource"},
    ]

    if frappe.db.exists("Register", REGISTER):
        reg = frappe.get_doc("Register", REGISTER)
    else:
        reg = frappe.get_doc({"doctype": "Register", "register_doctype": REGISTER})
    reg.update(values)
    reg.set("fields", fields)
    reg.set("control_negative", [])  # turnover register: no control (docs: «Контроль»)
    reg.flags.ignore_validate = True
    reg.save(ignore_permissions=True)

    try:
        from frappe.beeone import db
        from frappe.beeone.registers.indexes import ensure_register_indexes

        ensure_register_indexes(reg)
        table = "tab" + REGISTER
        if db.table_exists(table):
            db.ensure_columns_index(table, "resource_load_resource_period", ["enterprise_resource", "start", "end"])
            db.ensure_columns_index(table, "resource_load_employee_start", ["employee", "start"])
            db.ensure_columns_index(table, "resource_load_customer_order", ["customer_order"])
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


class ResourceLoadRegister(Document):
    def before_insert(self):
        # the register is written by posting (record sets), which does not go through the document insert
        frappe.throw(_("Регістр „Завантаження ресурсів“ змінюють лише документи проведення"), frappe.PermissionError)
