# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Financial Result: turnover register of profit and loss by business line and result group (FIN-014). Rows are written only by the Month Closing step."""

import frappe
from frappe import _
from frappe.model.document import Document

REGISTER = "Financial Result"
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
        "register_kind": "Accumulation: Turnover",
        "registrar_type_field": "registrar_type",
        "registrar_field": "registrar",
        "line_no_field": "line_no",
        "date_field": "posting_date",
        "time_field": "posting_time",
        "direction_field": "direction",
        "totals": "Monthly turnovers",
    }
    fields = [
        field("organization", "Dimension", 1),
        field("business_line", "Dimension"),
        field("item_group", "Dimension"),
        field("income", "Resource"),
        field("expense", "Resource"),
        field("result", "Resource"),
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
            db.ensure_columns_index(
                table, "financial_result_period", ["organization", "business_line"]
            )
    except Exception:
        frappe.log_error("Financial Result: indexes were not created")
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


class FinancialResult(Document):
    def validate(self):
        """result = income − expense for the row."""
        self.result = round((self.income or 0) - (self.expense or 0), 2)

    def before_insert(self):
        # the register is written by posting (record sets), which does not go through the document insert
        frappe.throw(_("Регістр „Фінансовий результат“ змінює лише закриття місяця"), frappe.PermissionError)
