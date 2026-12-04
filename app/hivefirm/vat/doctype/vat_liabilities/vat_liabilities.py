# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""VAT Liabilities: turnover accumulation register of VAT liabilities by tax invoices and adjustment calculations (PDV-003). Rows are written only by posting documents."""

import frappe
from frappe import _
from frappe.model.document import Document

REGISTER = "VAT Liabilities"
WRITE_RIGHTS = {"write", "create", "delete", "submit", "cancel", "amend"}
# registrars of the register: tax invoice and adjustment calculation (docs: «Хто пише»)
TAX_DOCUMENT_TYPES = ("Tax Invoice", "Tax Invoice Adjustment", "Adjustment Calculation")

INDEXES = {
    "vat_liabilities_period": ["organization", "tax_period"],
    "vat_liabilities_document": ["tax_document"],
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
        "register_kind": "Accumulation: Turnover",
        "registrar_type_field": "registrar_type",
        "registrar_field": "registrar",
        "line_no_field": "line_no",
        "date_field": "posting_date",
        "time_field": "posting_time",
        "direction_field": "movement",
        "totals": "Monthly turnovers",
        # no balance control: the totals are written at the commit, parallel postings of one key do not queue (beeone)
        "defer_totals": 1,
    }
    fields = [
        dimension("organization", 1),
        dimension("tax_period"),
        dimension("counterparty"),
        dimension("vat_rate"),
        dimension("operation_class"),
        dimension("tax_document_type"),
        dimension("tax_document"),
        {"doctype": "Register Field", "fieldname": "base", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "vat_amount", "role": "Resource"},
    ]

    if frappe.db.exists("Register", REGISTER):
        reg = frappe.get_doc("Register", REGISTER)
    else:
        reg = frappe.get_doc({"doctype": "Register", "register_doctype": REGISTER})
    reg.update(values)
    reg.set("fields", fields)
    # no negative-balance control: reductions are negative resources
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


class VATLiabilities(Document):
    def validate(self):
        document_type = self.get("tax_document_type")
        if document_type and document_type not in TAX_DOCUMENT_TYPES:
            frappe.throw(_("Тип документа ПН „{0}“ недопустимий").format(document_type))

    def before_insert(self):
        # the register is written by posting (record sets), which does not go through the document insert
        frappe.throw(_("Регістр „Податкові зобов'язання ПДВ“ змінюють лише документи проведення"), frappe.PermissionError)
