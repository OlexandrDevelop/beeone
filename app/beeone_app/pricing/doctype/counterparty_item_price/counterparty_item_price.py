# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Counterparty Item Price: periodic information register of counterparty item prices (CIN-005). Rows are written only by the registrar document."""

import frappe
from frappe.model.document import Document

REGISTER = "Counterparty Item Price"
WRITE_RIGHTS = {"write", "create", "delete", "submit", "cancel", "amend"}
INDEXES = (
    ("counterparty_price_type", "item", "item_variant", "period"),
    ("counterparty", "item"),
    ("registrar",),
)


def ensure_register():
    """Ensure the platform Register document exists and is up to date for Item Price."""
    if not hasattr(frappe, "db") or not frappe.db:
        return
    if not frappe.db.exists("DocType", "Register"):
        return

    def dimension(fieldname):
        return {"doctype": "Register Field", "fieldname": fieldname, "role": "Dimension", "restrict_rows": 0}

    fields = [
        dimension("counterparty_price_type"),
        {"doctype": "Register Field", "fieldname": "counterparty", "role": "Dimension", "restrict_rows": 1},
        dimension("item"),
        dimension("item_variant"),
        {"doctype": "Register Field", "fieldname": "price", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "uom", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "conversion_factor", "role": "Resource"},
    ]
    values = {
        "register_kind": "Information: Periodic",
        "date_field": "period",
        "registrar_field": "registrar",
        "totals": "None",
    }

    if frappe.db.exists("Register", REGISTER):
        reg = frappe.get_doc("Register", REGISTER)
    else:
        reg = frappe.get_doc({"doctype": "Register", "register_doctype": REGISTER})
    reg.update(values)
    reg.set("fields", fields)
    reg.flags.ignore_validate = True
    reg.save(ignore_permissions=True)

    try:
        from frappe.beeone.registers.indexes import ensure_register_indexes

        ensure_register_indexes(reg)
    except Exception:
        pass
    try:
        from frappe.beeone.registers.meta import clear_cache

        clear_cache()
    except Exception:
        pass


def on_doctype_update():
    for columns in INDEXES:
        try:
            frappe.db.add_index(REGISTER, list(columns), index_name="idx_" + "_".join(columns))
        except Exception:
            pass
    ensure_register()


after_doctype_insert = on_doctype_update


def has_permission(doc, ptype=None, user=None, **kwargs):
    """Nobody changes the register by hand, including the manager and the administrator."""
    if ptype in WRITE_RIGHTS:
        return False
    return True


class CounterpartyItemPrice(Document):
    def check_direct_register_write(self):
        # system code (the registrar document, factories) inserts with ignore_permissions; a user is stopped by has_permission
        if self.flags.ignore_permissions:
            return
        super().check_direct_register_write()
