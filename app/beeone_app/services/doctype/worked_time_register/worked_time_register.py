# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Worked Time Register: accumulation (turnover) register of worked hours and piecework volumes (ROB-005). Rows are written only by posting documents."""

import frappe
from frappe import _
from frappe.model.document import Document

REGISTER = "Worked Time Register"
WRITE_RIGHTS = {"write", "create", "delete", "submit", "cancel", "amend"}
# The documents that may stand in the composite dimension «Order» (docs: «Структура»)
ORDER_TYPES = ("Customer Order", "Production Order")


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
        # the day of the time sheet / piecework row, not the date of the document (T-3122: check-registers skips the date)
        "own_date": 1,
        "time_field": "posting_time",
        "direction_field": "direction",
        "totals": "Monthly turnovers",
    }
    fields = [
        dimension("organization", 1),
        dimension("employee"),
        dimension("record_kind"),
        dimension("work_kind"),
        dimension("item"),
        dimension("order"),
        dimension("department"),
        {"doctype": "Register Field", "fieldname": "is_billable", "role": "Attribute"},
        {"doctype": "Register Field", "fieldname": "exclude_from_payroll", "role": "Attribute"},
        {"doctype": "Register Field", "fieldname": "hours", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "piece_qty", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "piece_amount", "role": "Resource"},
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
            db.ensure_columns_index(table, "worked_time_employee_period", ["employee", "posting_date"])
            db.ensure_columns_index(table, "worked_time_order", ["order"])
            db.ensure_columns_index(table, "worked_time_work_kind", ["work_kind"])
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


class WorkedTimeRegister(Document):
    def before_naming(self):
        # record sets (posting) do not run validate, but they name every row: the whitelist is checked here too
        self.check_order_type()

    def validate(self):
        self.check_order_type()

    def check_order_type(self):
        if self.order_type and self.order_type not in ORDER_TYPES:
            frappe.throw(_("Недопустимий тип замовлення „{0}“").format(self.order_type))

    def before_insert(self):
        # the register is written by posting (record sets), which does not go through the document insert
        frappe.throw(_("Регістр „Відпрацьований час“ змінюють лише документи проведення"), frappe.PermissionError)
