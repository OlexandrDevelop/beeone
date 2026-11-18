# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import frappe
from frappe import _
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
        self._check_object()
        self._check_account()
        self._check_currency_account()
        self._check_warehouse()
        self._check_expense_element()
        self._check_unique()

    def _object_title(self):
        meta = frappe.get_meta(self.object_type)
        title = meta.get_title_field() if meta.title_field else None
        return (frappe.db.get_value(self.object_type, self.object, title) if title else None) or self.object

    def _check_object(self):
        from hivefirm.ledger.doctype.ledger_account_mapping.ledger_account_mapping_form import (
            _filters_for,
            _object_type_allowed,
        )

        if not self.object:
            return
        allowed = _object_type_allowed(self.object_type, self.account_purpose)
        if allowed:
            filters = {k: v for k, v in _filters_for(self.account_purpose, self.object_type).items() if k != "deletion_mark"}
            allowed = bool(frappe.db.exists(self.object_type, {"name": self.object, **filters}))
        if not allowed:
            frappe.throw(
                _("Object «{0}» cannot have the account purpose «{1}»").format(
                    self._object_title(), _(self.account_purpose)
                )
            )

    def _check_account(self):
        from hivefirm.ledger.doctype.ledger_account_mapping.ledger_account_mapping_form import _account_allowed

        if not self.account:
            return
        flags = frappe.db.get_value("Ledger Account", self.account, ["is_group", "off_balance"], as_dict=True)
        if flags is None or flags.is_group or flags.off_balance or not _account_allowed(self.account, self.account_purpose):
            frappe.throw(
                _("Account {0} cannot be used as «{1}»").format(self.account, _(self.account_purpose))
            )
        if self.account_purpose == "stock":
            account = frappe.get_doc("Ledger Account", self.account)
            if not account.quantity_accounting or "item" not in [row.subconto_kind for row in account.subconto]:
                frappe.throw(_("Account {0} does not keep records by item").format(self.account))

    def _check_currency_account(self):
        from hivefirm.ledger.doctype.ledger_account_mapping.ledger_account_mapping_form import (
            CURRENCY_ACCOUNT_PREFIXES,
        )

        if not self.currency_account:
            return
        flags = frappe.db.get_value(
            "Ledger Account", self.currency_account, ["is_group", "currency_accounting"], as_dict=True
        )
        if flags is None or flags.is_group or not flags.currency_accounting or not str(
            self.currency_account
        ).startswith(CURRENCY_ACCOUNT_PREFIXES):
            frappe.throw(_("Account {0} does not keep currency records").format(self.currency_account))

    def _check_warehouse(self):
        from hivefirm.ledger.doctype.ledger_account_mapping.ledger_account_mapping_form import (
            STOCK,
            WAREHOUSE_TYPES,
        )

        if self.account_purpose not in STOCK:
            self.warehouse = None
        if not self.warehouse:
            return
        unit = frappe.db.get_value("Business Unit", self.warehouse, ["unit_type", "organization"], as_dict=True)
        if unit is None or unit.unit_type not in WAREHOUSE_TYPES:
            frappe.throw(_("Business unit «{0}» is not a warehouse").format(self.warehouse))
        if unit.organization and self.organization and unit.organization != self.organization:
            frappe.throw(
                _("Warehouse «{0}» does not belong to organization «{1}»").format(self.warehouse, self.organization)
            )

    def _check_expense_element(self):
        if self.account_purpose != "income_expense" or self.expense_element or not self.object:
            return
        if self.object_type == "Income Expense Item" and (
            frappe.db.get_value("Income Expense Item", self.object, "item_kind") == "expense"
        ):
            frappe.throw(_("Expense element is required for an expense item"), frappe.MandatoryError)

    def _check_unique(self):
        # raised here, not by the unique index, so that the database transaction stays usable
        where = " and ".join(f'coalesce("{name}", \'\') = %s' for name in KEY)
        values = [self.get(name) or "" for name in KEY]
        found = frappe.db.sql(
            f'select name from "{TABLE}" where {where} and name != %s limit 1', (*values, self.name or "")
        )
        if found:
            frappe.throw(
                _("An account is already specified for {0} / {1} / {2} / {3}").format(
                    _(self.account_purpose),
                    self.organization or _("all organizations"),
                    self.object or _("by default"),
                    self.warehouse or "",
                ),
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
