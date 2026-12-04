# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payment Calendar: accumulation register of planned payments (GRO-005). Rows are written only by posting documents."""

import frappe
from frappe import _
from frappe.model.document import Document

REGISTER = "Payment Calendar"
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
        "register_kind": "Accumulation: Balance",
        "registrar_type_field": "registrar_type",
        "registrar_field": "registrar",
        "line_no_field": "line_no",
        "date_field": "posting_date",
        "time_field": "posting_time",
        # `direction` is the dimension «Напрям платежу», so the movement lives in its own field
        "direction_field": "movement",
        "totals": "Monthly turnovers + current balance",
    }
    fields = [
        dimension("payment_date"),
        dimension("organization", 1),
        dimension("direction"),
        dimension("cash_flow_item"),
        dimension("counterparty"),
        dimension("contract"),
        dimension("planning_document_type"),
        dimension("planning_document"),
        dimension("currency"),
        {"doctype": "Register Field", "fieldname": "amount_currency", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "amount", "role": "Resource"},
    ]

    if frappe.db.exists("Register", REGISTER):
        reg = frappe.get_doc("Register", REGISTER)
    else:
        reg = frappe.get_doc({"doctype": "Register", "register_doctype": REGISTER})
    reg.update(values)
    reg.set("fields", fields)
    # the plan may be overpaid: the balance can go negative, nothing is controlled
    reg.set("control_negative", [])
    reg.flags.ignore_validate = True
    reg.save(ignore_permissions=True)

    try:
        from frappe.beeone import db
        from frappe.beeone.registers.indexes import ensure_register_indexes

        ensure_register_indexes(reg)
        table = "tab" + REGISTER
        if db.table_exists(table):
            db.ensure_columns_index(table, "payment_calendar_date", ["organization", "payment_date"])
    except Exception:
        frappe.log_error("Payment Calendar: indexes were not created")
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


class PaymentCalendar(Document):
    def before_naming(self):
        """Record sets do not run `validate`, but they always name the row: the payment direction is checked here."""
        from beeone_app.money.enums import ids

        direction = self.get("direction")
        if direction and direction not in ids("payment_direction"):
            frappe.throw(_("Напрям платежу „{0}“ не існує").format(direction), frappe.ValidationError)

    def before_insert(self):
        # the register is written by posting (record sets), which does not go through the document insert
        frappe.throw(_("Регістр „Платіжний календар“ змінюють лише документи проведення"), frappe.PermissionError)
