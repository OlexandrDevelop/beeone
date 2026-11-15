# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import frappe
from frappe.model.document import Document

DOCTYPE = "Ledger Account Mapping"
TABLE = "tab" + DOCTYPE
KEY = ("account_purpose", "organization", "object_type", "object", "warehouse")
LOOKUP = ("account_purpose", "object", "organization", "warehouse")
KEY_INDEX = "ledger_account_mapping_key"
LOOKUP_INDEX = "ledger_account_mapping_lookup"

DIMENSIONS = (
    ("account_purpose", False),
    ("organization", True),
    ("object_type", False),
    ("object", False),
    ("warehouse", False),
)
SELECTS = ("account_purpose", "expense_element")
RESOURCES = ("account", "currency_account", "expense_element")


class LedgerAccountMapping(Document):
    """A row of the information register «Рахунки обліку»: purpose, organization, object, warehouse -> account."""

    def _set_defaults(self):
        # a Select would silently take its first option; the purpose must be chosen, the element may stay empty
        given = {name: self.get(name) for name in SELECTS}
        super()._set_defaults()
        for name, value in given.items():
            if not value:
                self.set(name, None)

    def validate(self):
        # raised here, not by the unique index, so that the database transaction stays usable
        where = " and ".join(f'coalesce("{name}", \'\') = %s' for name in KEY)
        values = [self.get(name) or "" for name in KEY]
        found = frappe.db.sql(
            f'select name from "{TABLE}" where {where} and name != %s limit 1', (*values, self.name or "")
        )
        if found:
            frappe.throw(
                frappe._("Ledger Account Mapping {0} with the same key already exists").format(found[0][0]),
                frappe.DuplicateEntryError,
            )


def ensure_register():
    """Create or update the Information: Plain register record of the mapping (no registrar, no totals)."""
    if not frappe.db.exists("DocType", "Register") or not frappe.db.exists("DocType", DOCTYPE):
        return None
    values = {"register_kind": "Information: Plain", "totals": "None"}
    fields = [
        {"doctype": "Register Field", "fieldname": name, "role": "Dimension", "restrict_rows": restrict}
        for name, restrict in DIMENSIONS
    ] + [{"doctype": "Register Field", "fieldname": name, "role": "Resource"} for name in RESOURCES]
    if frappe.db.exists("Register", DOCTYPE):
        reg = frappe.get_doc("Register", DOCTYPE)
        reg.update(values)
        reg.set("fields", fields)
        reg.flags.ignore_validate = True  # the resources are Link/Select, not numeric
        reg.save(ignore_permissions=True)
    else:
        reg = frappe.get_doc({"doctype": "Register", "register_doctype": DOCTYPE, **values, "fields": fields})
        reg.flags.ignore_validate = True
        reg.insert(ignore_permissions=True)
    try:
        from frappe.beeone.registers.meta import clear_cache

        clear_cache()
    except Exception:
        pass
    return reg


def ensure_indexes():
    """The unique key (empty parts coalesced into '') and the lookup index."""
    if not frappe.db.table_exists(DOCTYPE):
        return
    coalesced = ", ".join(f'coalesce("{c}", \'\')' for c in KEY)
    frappe.db.sql_ddl(f'create unique index if not exists "{KEY_INDEX}" on "{TABLE}" ({coalesced})')
    lookup = ", ".join(f'"{c}"' for c in LOOKUP)
    frappe.db.sql_ddl(f'create index if not exists "{LOOKUP_INDEX}" on "{TABLE}" ({lookup})')


def on_doctype_update():
    ensure_indexes()
    ensure_register()
