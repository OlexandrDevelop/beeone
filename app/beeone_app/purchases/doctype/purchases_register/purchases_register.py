# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Purchases Register: turnover of purchases by documents (ZAK-006). Rows are written only by posting documents."""

import frappe
from frappe import _
from frappe.model.document import Document

REGISTER = "Purchases Register"
WRITE_RIGHTS = {"write", "create", "delete", "submit", "cancel", "amend"}


def ensure_register():
    """Ensure the platform Register document exists and is up to date for Purchases Register."""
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
        dimension("purchase_document"),
        dimension("counterparty", 1),
        dimension("contract"),
        dimension("supplier_order"),
        dimension("item"),
        dimension("item_variant"),
        dimension("batch"),
        dimension("warehouse", 1),
        dimension("department"),
        dimension("responsible"),
        dimension("currency"),
        {"doctype": "Register Field", "fieldname": "qty", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "amount", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "vat_amount", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "amount_currency", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "landed_cost", "role": "Resource"},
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
            for dimension in ("organization", "counterparty", "item"):
                db.ensure_columns_index(table, f"purchases_{dimension}_period", [dimension, "posting_date"])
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


class PurchasesRegister(Document):
    def before_insert(self):
        # the register is written by posting (record sets), which does not go through the document insert
        frappe.throw(_("Регістр „Закупівлі“ змінюють лише документи проведення"), frappe.PermissionError)
