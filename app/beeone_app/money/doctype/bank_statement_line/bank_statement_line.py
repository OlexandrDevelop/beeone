# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Bank Statement Line: technical DocType of the bank exchange (GRO-008). Lines are created only by the exchange processing.

Behaviour (GRO-267), checks on write (GRO-268, in bank_statement_line_form.py), forms (GRO-269) and archiving (GRO-270) belong to other tasks.
"""

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.core.catalog import HiveFirmCatalog

DOCTYPE = "Bank Statement Line"
# the document types are in GRO-012/013; the restriction is checked by name, so they need not exist yet
DOCUMENT_TYPES = ("Bank Receipt", "Bank Payment")
WRITE_RIGHTS = {"create", "delete"}
# the results of the recognition (GRO-286): written by the exchange processing only
SUGGESTED_FIELDS = ("suggested_kind", "suggested_document_type", "suggested_document")


def _allowed_organizations(user):
    """Organizations the user is limited to, or None when the user is not limited."""
    if user == "Administrator":
        return None
    values = frappe.get_all(
        "User Permission", filters={"user": user, "allow": "Organization"}, pluck="for_value", ignore_permissions=True
    )
    return values or None


def has_permission(doc, ptype=None, user=None, **kwargs):
    user = user or frappe.session.user
    organizations = _allowed_organizations(user)
    if organizations is None:
        return True
    account = doc.get("bank_account")
    if not account:
        return True
    return frappe.db.get_value("Bank Account", account, "owner") in organizations


def permission_query_conditions(user=None):
    user = user or frappe.session.user
    organizations = _allowed_organizations(user)
    if organizations is None:
        return ""
    return "`tabBank Statement Line`.`bank_account` in (select `name` from `tabBank Account` where `owner` in ({}))".format(
        ", ".join(frappe.db.escape(organization) for organization in organizations)
    )


def get_link_title(name):
    """The presentation of a line in links: «{date} {amount} {counterparty}»."""
    values = frappe.db.get_value(
        DOCTYPE, name, ["operation_date", "amount", "counterparty", "counterparty_name"], as_dict=True
    )
    if not values:
        return name
    title = None
    if values.counterparty:
        title = frappe.db.get_value("Counterparty", values.counterparty, "counterparty_name")
    return f"{values.operation_date} {flt(values.amount):.2f} {title or values.counterparty_name or ''}".strip()


def on_doctype_update():
    from frappe.beeone import db

    frappe.db.add_unique(DOCTYPE, ("bank_account", "external_id"))
    table = "tab" + DOCTYPE
    db.ensure_columns_index(table, "account_date", ["bank_account", "operation_date"])
    db.ensure_columns_index(table, "line_state", ["line_state"])


after_doctype_insert = on_doctype_update


def get_matching_loan(line, organization=None, currency=None):
    """GRO-335: the Loan whose contract is the contract recognized in the statement line (name); None when there is no
    single such loan of the organization (and the currency) that is not marked for deletion."""
    contract = frappe.db.get_value(DOCTYPE, line, "contract") if line else None
    if not contract:
        return None
    filters = {"contract": contract, "deletion_mark": 0}
    if organization:
        filters["organization"] = organization
    if currency:
        filters["currency"] = currency
    found = frappe.get_all("Loan", filters=filters, pluck="name", limit=2)
    return found[0] if len(found) == 1 else None


class BankStatementLine(HiveFirmCatalog):
    def check_permission(self, permtype="read", *args, **kwargs):
        # lines are created only by the exchange processing, which sets the flag
        if permtype == "create" and frappe.flags.get("bank_import"):
            return True
        return super().check_permission(permtype, *args, **kwargs)

    def validate(self):
        super().validate()
        from beeone_app.money.doctype.bank_statement_line import bank_statement_line_form as form

        form.check_write(self)
        self._check_unique_external_id()
        form.check_protected_fields(self)
        form.check_state_change(self)
        form.check_document(self)
        self._check_suggested_fields()
        if self.document_type and self.document_type not in DOCUMENT_TYPES:
            frappe.throw(_("Створений документ може бути лише „Bank Receipt“ або „Bank Payment“"))

    def _check_suggested_fields(self):
        if frappe.flags.get("bank_import") or self.is_new():
            return
        before = self.get_doc_before_save()
        for fieldname in SUGGESTED_FIELDS:
            if before and (self.get(fieldname) or None) != (before.get(fieldname) or None):
                frappe.throw(_("Поле „{0}“ рядка виписки змінювати не можна").format(_(self.meta.get_label(fieldname))))

    def on_trash(self):
        from beeone_app.money.doctype.bank_statement_line import bank_statement_line_form as form

        form.check_delete(self)

    def _check_unique_external_id(self):
        """The unique index (bank_account, external_id) guards the table; this gives the caller the duplicate error."""
        if not (self.bank_account and self.external_id):
            return
        duplicate = frappe.db.exists(
            DOCTYPE, {"bank_account": self.bank_account, "external_id": self.external_id, "name": ["!=", self.name or ""]}
        )
        if duplicate:
            frappe.throw(
                _("Рядок виписки з зовнішнім ідентифікатором „{0}“ для цього рахунку вже існує").format(self.external_id),
                frappe.DuplicateEntryError,
            )
