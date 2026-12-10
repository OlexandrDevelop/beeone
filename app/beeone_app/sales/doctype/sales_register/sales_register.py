# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Sales Register: turnover of sales by documents (PRD-004). Rows are written only by posting documents."""

import frappe
from frappe import _
from frappe.model.document import Document

REGISTER = "Sales Register"
WRITE_RIGHTS = {"write", "create", "delete", "submit", "cancel", "amend"}
COST_RIGHT = "Бачити собівартість"
# The sales documents that may stand in the register (docs: «Контроль»); some of them are made by later tasks.
SALES_DOCUMENT_TYPES = (
    "Sales Shipment",
    "Service Act",
    "Customer Return",
    "Commission Agent Report",
    "POS Receipt",
    "POS Return",
    "Retail Sales Report Doc",
    "Toller Report",
    "Month Closing",
)


def ensure_register():
    """Ensure the platform Register document exists and is up to date for Sales Register."""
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
        "totals": "Monthly turnovers",
        # no balance control: the totals are written at the commit, parallel postings of one key do not queue (beeone)
        "defer_totals": 1,
    }
    fields = [
        dimension("organization", 1),
        dimension("sales_document"),
        dimension("counterparty", 1),
        dimension("contract"),
        dimension("customer_order"),
        dimension("item"),
        dimension("item_variant"),
        dimension("batch"),
        dimension("warehouse", 1),
        dimension("department"),
        dimension("responsible"),
        dimension("business_line"),
        dimension("discount_card"),
        dimension("currency"),
        {"doctype": "Register Field", "fieldname": "qty", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "amount", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "vat_amount", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "amount_currency", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "discount_amount", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "cost", "role": "Resource"},
    ]

    if not frappe.db.exists("Role", COST_RIGHT):
        frappe.get_doc({"doctype": "Role", "role_name": COST_RIGHT, "desk_access": 1}).insert(ignore_permissions=True)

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
            for dimension in ("organization", "counterparty", "item", "discount_card"):
                db.ensure_columns_index(table, f"sales_{dimension}_period", [dimension, "posting_date"])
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


class SalesRegister(Document):
    def before_naming(self):
        # record sets (posting) do not run validate, but they name every row: the whitelist is checked here too
        self.check_sales_document_type()

    def validate(self):
        self.check_sales_document_type()

    def check_sales_document_type(self):
        if self.sales_document_type and self.sales_document_type not in SALES_DOCUMENT_TYPES:
            frappe.throw(_("Недопустимий тип документа продажу „{0}“").format(self.sales_document_type))

    def before_insert(self):
        # the register is written by posting (record sets), which does not go through the document insert
        frappe.throw(_("Регістр „Продажі“ змінюють лише документи проведення"), frappe.PermissionError)
