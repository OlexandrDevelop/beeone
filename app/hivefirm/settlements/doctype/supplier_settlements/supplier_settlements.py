# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Supplier Settlements: accumulation register of debts to suppliers and advances to them (VZR-003). Rows are written only by posting documents."""

import frappe
from frappe import _
from frappe.model.document import Document

REGISTER = "Supplier Settlements"
WRITE_RIGHTS = {"write", "create", "delete", "submit", "cancel", "amend"}

SETTLEMENT_DOCUMENT_TYPES = (
    "Purchase Receipt",
    "Supplier Return",
    "Landed Cost",
    "Consignor Report",
    "Cash Payment",
    "Bank Payment",
    "Expense Report",
    "Debt Offset",
    "Debt Adjustment",
    "Opening Balance Entry",
    "Month Closing",
    # registrars of "refund from the supplier"; a receipt document is a valid settlement document of an advance
    "Cash Receipt",
    "Bank Receipt",
    "Other Expenses",
)

INDEXES = {
    "supplier_settlements_contract": ["organization", "counterparty", "contract", "settlement_type"],
    "supplier_settlements_document": ["settlement_document_type", "settlement_document"],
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
        "direction_field": "direction",
        "totals": "Monthly turnovers + current balance",
        # no balance control: the totals are written at the commit, parallel postings of one key do not queue (beeone)
        "defer_totals": 1,
    }
    fields = [
        dimension("organization", 1),
        dimension("counterparty", 1),
        dimension("contract"),
        dimension("settlement_document_type"),
        dimension("settlement_document"),
        dimension("supplier_order"),
        dimension("settlement_type"),
        {"doctype": "Register Field", "fieldname": "amount_currency", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "amount", "role": "Resource"},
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
            for tag, columns in INDEXES.items():
                db.ensure_columns_index(table, tag, columns)
    except Exception:
        frappe.log_error("Supplier Settlements: indexes were not created")
    try:
        from frappe.beeone.registers.meta import clear_cache

        clear_cache()
    except Exception:
        pass


def on_doctype_update():
    ensure_register()


after_doctype_insert = on_doctype_update


def has_permission(doc, ptype=None, user=None, **kwargs):
    """Nobody changes the register by hand; rows are limited by the allowed organizations and counterparties."""
    if ptype in WRITE_RIGHTS:
        return False
    from frappe.beeone.registers.rights import has_row_access

    return has_row_access(doc, user, REGISTER)


def permission_query_conditions(user=None):
    from frappe.beeone.registers.rights import query_conditions

    return query_conditions(REGISTER, user)


class SupplierSettlements(Document):
    def validate(self):
        document_type = self.get("settlement_document_type")
        if document_type and document_type not in SETTLEMENT_DOCUMENT_TYPES:
            frappe.throw(_("Тип документа розрахунків „{0}“ недопустимий").format(document_type))

    def before_insert(self):
        # the register is written by posting (record sets), which does not go through the document insert
        frappe.throw(_("Регістр „Розрахунки з постачальниками“ змінюють лише документи проведення"), frappe.PermissionError)
