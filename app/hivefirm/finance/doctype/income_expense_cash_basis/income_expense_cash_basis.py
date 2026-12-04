# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Income Expense Cash Basis: turnover register of incomes and expenses by the cash method (FIN-012). Rows are written only by posting documents."""

import frappe
from frappe import _
from frappe.model.document import Document

REGISTER = "Income Expense Cash Basis"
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
        field("income_expense_item", "Dimension"),
        field("settlement_document", "Dimension"),
        field("payment_document", "Dimension"),
        field("income", "Resource"),
        field("expense", "Resource"),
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
                table, "income_expense_cash_basis_period", ["organization", "business_line", "posting_date"]
            )
    except Exception:
        frappe.log_error("Income Expense Cash Basis: indexes were not created")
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


class IncomeExpenseCashBasis(Document):
    def validate(self):
        """Settlement and payment documents are documents of the system (submittable), not catalogs."""
        for name in ("settlement_document", "payment_document"):
            kind = self.get(name + "_type")
            if (self.get(name) or kind) and not (kind and frappe.db.get_value("DocType", kind, "is_submittable")):
                frappe.throw(_("Тип документа має бути документом обліку"), frappe.ValidationError)

    def before_insert(self):
        # the register is written by posting (record sets), which does not go through the document insert
        frappe.throw(_("Регістр „Доходи і витрати касовим методом“ змінюють лише документи проведення"), frappe.PermissionError)
