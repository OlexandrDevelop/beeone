# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""VAT Credit: turnover register of the input VAT credit by registered incoming tax invoices (PDV-004). Rows are written only by posting documents."""

import frappe
from frappe import _
from frappe.model.document import Document

REGISTER = "VAT Credit"
WRITE_RIGHTS = {"write", "create", "delete", "submit", "cancel", "amend"}
CREDIT_KINDS = ("full", "none", "pro_rata")
INDEXES = {
    "vat_credit_organization_period": ["organization", "tax_period"],
    "vat_credit_counterparty": ["counterparty"],
}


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
        "direction_field": "movement",
        "totals": "Monthly turnovers",
        # no balance control: the totals are written at the commit, parallel postings of one key do not queue (beeone)
        "defer_totals": 1,
    }
    fields = [field("organization", "Dimension", 1)]
    fields += [
        field(name, "Dimension") for name in ("tax_period", "counterparty", "vat_rate", "credit_kind", "tax_document")
    ]
    fields += [field(name, "Resource") for name in ("base", "credit_vat", "non_credit_vat")]

    if frappe.db.exists("Register", REGISTER):
        reg = frappe.get_doc("Register", REGISTER)
    else:
        reg = frappe.get_doc({"doctype": "Register", "register_doctype": REGISTER})
    reg.update(values)
    reg.set("fields", fields)
    # negative balances are not controlled (docs: «Контроль»)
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


class VATCredit(Document):
    def validate(self):
        if self.get("credit_kind") and self.credit_kind not in CREDIT_KINDS:
            frappe.throw(_("Недопустимий тип кредиту „{0}“").format(self.credit_kind))

    def before_insert(self):
        # the register is written by posting (record sets), which does not go through the document insert
        frappe.throw(_("Регістр „Податковий кредит ПДВ“ змінюють лише документи проведення"), frappe.PermissionError)
