# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""VAT First Event: accumulation register of the first events that have not been covered by a tax invoice yet (PDV-002). Rows are written only by posting documents."""

import frappe
from frappe import _
from frappe.model.document import Document

REGISTER = "VAT First Event"
WRITE_RIGHTS = {"write", "create", "delete", "submit", "cancel", "amend"}

EVENT_DOCUMENT_TYPES = (
    "Sales Shipment",
    "Service Act",
    "Customer Return",
    "Commission Agent Report",
    "Cash Receipt",
    "Bank Receipt",
    "Card Payment",
    "Retail Shift",
    "Cash Payment",
    "Bank Payment",
    "Debt Offset",
    "Debt Adjustment",
    "Opening Balance Entry",
)

INDEXES = {
    "vat_first_event_contract": ["organization", "direction", "contract"],
    "vat_first_event_document": ["event_document_type", "event_document"],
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
        "register_kind": "Accumulation: Balance",
        "registrar_type_field": "registrar_type",
        "registrar_field": "registrar",
        "line_no_field": "line_no",
        "date_field": "posting_date",
        "time_field": "posting_time",
        # «Напрям» is a dimension of the register, so the movement column has its own name
        "direction_field": "movement",
        "totals": "Monthly turnovers + current balance",
    }
    fields = [field("organization", "Dimension", 1)]
    fields += [
        field(name, "Dimension")
        for name in (
            "direction",
            "counterparty",
            "contract",
            "event_document_type",
            "event_document",
            "vat_rate",
            "event_kind",
        )
    ]
    fields += [field("base", "Resource"), field("vat_amount", "Resource")]
    control = [{"doctype": "Register Control Field", "fieldname": n} for n in ("base", "vat_amount")]

    if frappe.db.exists("Register", REGISTER):
        reg = frappe.get_doc("Register", REGISTER)
    else:
        reg = frappe.get_doc({"doctype": "Register", "register_doctype": REGISTER})
    reg.update(values)
    reg.set("fields", fields)
    reg.set("control_negative", control)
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


class VATFirstEvent(Document):
    def validate(self):
        document_type = self.get("event_document_type")
        if document_type and document_type not in EVENT_DOCUMENT_TYPES:
            frappe.throw(_("Тип документа першої події „{0}“ недопустимий").format(document_type))

    def before_insert(self):
        # the register is written by posting (record sets), which does not go through the document insert
        frappe.throw(_("Регістр „Перша подія ПДВ“ змінюють лише документи проведення"), frappe.PermissionError)
