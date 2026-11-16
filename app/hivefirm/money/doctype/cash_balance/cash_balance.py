# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Cash Balance: accumulation register of cash and bank balances (GRO-004). Rows are written only by posting documents."""

import frappe
from frappe import _
from frappe.model.document import Document

REGISTER = "Cash Balance"
WRITE_RIGHTS = {"write", "create", "delete", "submit", "cancel", "amend"}
ACCOUNT_TYPES = {"cash": "Cash Box", "bank": "Bank Account"}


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
    }
    fields = [
        dimension("organization", 1),
        dimension("cash_kind"),
        dimension("cash_account"),
        dimension("currency"),
        {"doctype": "Register Field", "fieldname": "amount_currency", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "amount", "role": "Resource"},
    ]
    control = [{"doctype": "Register Control Field", "fieldname": "amount_currency"}]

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
            db.ensure_columns_index(table, "cash_balance_account", ["organization", "cash_account", "posting_date"])
    except Exception:
        frappe.log_error("Cash Balance: indexes were not created")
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


class CashBalance(Document):
    def validate(self):
        """The type of the account follows the cash kind; an account of another kind is rejected."""
        expected = ACCOUNT_TYPES.get(self.get("cash_kind"))
        if not expected:
            return
        self.cash_account_type = expected
        account = self.get("cash_account")
        if account and not self._account_of_organization(expected, account):
            frappe.throw(_("Рахунок „{0}“ не належить до типу грошових коштів „{1}“").format(account, expected))

    def _account_of_organization(self, doctype, account):
        """Cash boxes and bank accounts are numbered separately, so the name alone does not tell the kind:
        the account must exist in the doctype of the cash kind and belong to the organization of the row."""
        if doctype == "Cash Box":
            owner = frappe.db.get_value("Cash Box", account, "organization")
        else:
            owner = frappe.db.get_value("Bank Account", account, "owner")
        if owner is None:
            return False
        return not self.get("organization") or owner == self.organization

    def before_insert(self):
        # the register is written by posting (record sets), which does not go through the document insert
        frappe.throw(_("Регістр „Грошові кошти“ змінюють лише документи проведення"), frappe.PermissionError)
