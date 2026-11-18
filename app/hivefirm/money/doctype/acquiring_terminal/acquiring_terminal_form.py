# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Acquiring Terminal: behavior of the header fields — organization, acquirer, contract, bank account, currency,
commission, availability (GRO-264); FND-004.

Source of truth: docs/гроші/еквайрингові-договори.md, "Поведінка полів › Шапка".
Server checks, choice limits and prohibitions are GRO-265.
"""

import frappe

from hivefirm.core.forms import on_change, on_copy, on_create

DOCTYPE = "Acquiring Terminal"
OTHER_KIND = "other"
COMMISSION_ITEM = "bank_services"  # predefined id of «Банківські послуги»
DELETION_ROLES = ("Бухгалтер-обліковець", "Керівник")
# documents that refer to the terminal: (doctype, link field)
DOCUMENT_LINKS = (
    ("Card Payment", "acquiring_terminal"),
    ("Bank Receipt", "acquiring_terminal"),
    ("Acquiring Settlements", "acquiring_terminal"),
)


def _get(doc, field, default=None):
    value = doc.get(field) if hasattr(doc, "get") else getattr(doc, field, None)
    return default if value is None else value


def _is_new(doc):
    if hasattr(doc, "is_new"):
        return bool(doc.is_new())
    return not _get(doc, "creation")


def _user_organization():
    """The main organization of the user (User Default); the constant default_organization is the fallback."""
    from hivefirm.company.settings import get_setting

    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    return organization or get_setting("default_organization")


def _account_currency(account):
    return frappe.db.get_value("Bank Account", account, "currency") if account else None


def _account_organization(account):
    owner = frappe.db.get_value("Bank Account", account, ["owner_doctype", "owner"], as_dict=True)
    return owner.owner if owner and owner.owner_doctype == "Organization" else None


def _single_other_contract(acquirer, organization):
    """The only «Інший» contract of the acquirer in the organization; none or several give None."""
    if not acquirer or not organization:
        return None
    found = frappe.get_all(
        "Counterparty Contract",
        filters={"counterparty": acquirer, "organization": organization, "contract_kind": OTHER_KIND, "deletion_mark": 0},
        pluck="name",
        limit=2,
    )
    return found[0] if len(found) == 1 else None


def _predefined_item():
    return frappe.db.get_value("Income Expense Item", {"predefined_id": COMMISSION_ITEM})


def _has_documents(doc):
    name = _get(doc, "name")
    if _is_new(doc) or not name:
        return False
    return any(frappe.db.exists(doctype, {field: name}) for doctype, field in DOCUMENT_LINKS)


@on_create(DOCTYPE)
def on_create_terminal(doc):
    doc.organization = _user_organization()
    doc.bank_account = (
        frappe.db.get_value("Organization", doc.organization, "main_bank_account") if doc.organization else None
    )
    doc.currency = _account_currency(doc.bank_account)
    doc.commission_percent = 0
    doc.commission_withheld = 1
    doc.is_inactive = 0
    doc.deletion_mark = 0
    doc.acquirer_contract = _single_other_contract(_get(doc, "acquirer"), doc.organization)


@on_copy(DOCTYPE)
def on_copy_terminal(doc, source):
    """The rest stays as in the original; the code is given anew at the first save."""
    doc.title = f"{_get(source, 'title', '')} (копія)"
    doc.code = None
    doc.terminal_id = None
    doc.deletion_mark = 0
    doc.is_inactive = 0


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """The account and the contract of another organization are cleared without a question; no account -> no currency."""
    organization = _get(doc, "organization")
    account = _get(doc, "bank_account")
    if account and _account_organization(account) != organization:
        doc.bank_account = None
        doc.currency = None
    contract = _get(doc, "acquirer_contract")
    if contract and frappe.db.get_value("Counterparty Contract", contract, "organization") != organization:
        doc.acquirer_contract = None


@on_change(DOCTYPE, "acquirer")
def on_change_acquirer(doc, row=None):
    doc.acquirer_contract = _single_other_contract(_get(doc, "acquirer"), _get(doc, "organization"))


@on_change(DOCTYPE, "bank_account")
def on_change_bank_account(doc, row=None):
    doc.currency = _account_currency(_get(doc, "bank_account"))


@on_change(DOCTYPE, "commission_percent")
def on_change_commission_percent(doc, row=None):
    """A positive percent fills an empty expense item with «Банківські послуги»; zero clears the item."""
    if float(_get(doc, "commission_percent", 0)) > 0:
        if not _get(doc, "commission_expense_item"):
            doc.commission_expense_item = _predefined_item()
    else:
        doc.commission_expense_item = None


def read_only_fields(doc):
    """`code` and `currency` always; `organization` and `acquirer` when the terminal has documents."""
    fields = ["code", "currency"]
    if _has_documents(doc):
        fields += ["organization", "acquirer"]
    return fields


def visible_fields(doc, roles=None):
    """All fields except those hidden by the options, the commission and the roles."""
    from hivefirm.company.settings import is_enabled

    hidden = set()
    if not is_enabled("use_multiple_organizations"):
        hidden.add("organization")
    if not is_enabled("use_contracts"):
        hidden.add("acquirer_contract")
    if float(_get(doc, "commission_percent", 0)) <= 0:
        hidden |= {"commission_expense_item", "commission_withheld"}
    if not is_enabled("use_retail"):
        hidden.add("retail_point")
    if roles is None:
        roles = frappe.get_roles()
    if not set(roles) & set(DELETION_ROLES):
        hidden.add("deletion_mark")
    return {df.fieldname for df in frappe.get_meta(DOCTYPE).fields} - hidden
