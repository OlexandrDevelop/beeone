# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-043: Ledger Account Mapping form behaviour — defaults, clearing on change, choice limits.

Source: docs/бухоблік/рахунки-обліку.md (Форма запису).
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "Ledger Account Mapping"

STOCK = ("stock", "consigned_stock")
ITEM_PURPOSES = ("stock", "revenue", "cost_of_sales", "consigned_stock")
CURRENCY_PURPOSES = ("settlements", "advances")

# purpose -> DocTypes allowed for the object
OBJECT_TYPES = {
    **{purpose: ("Item", "Item Category") for purpose in ITEM_PURPOSES},
    "settlements": ("Counterparty", "Counterparty Contract"),
    "advances": ("Counterparty", "Counterparty Contract"),
    "income_expense": ("Income Expense Item",),
    "payroll_expense": ("Business Unit", "Earning Deduction Kind"),
}

# purpose -> code prefixes of the accounts that may be chosen (subaccounts included)
ACCOUNT_PREFIXES = {
    "stock": ("15", "20", "22", "26", "28"),
    "consigned_stock": ("283",),
    "revenue": ("70", "71"),
    "cost_of_sales": ("90", "943"),
    "settlements": ("36", "37", "63", "68"),
    "advances": ("36", "371", "63", "681"),  # 1С УТП веде аванси на 361 / 631 (T-2717)
    "income_expense": ("23", "39", "69", "7", "9"),
    "payroll_expense": ("23", "91", "92", "93", "949"),
}
CURRENCY_ACCOUNT_PREFIXES = ("36", "37", "63", "68")
CURRENCY_COUNTERPART = {"361": "362", "631": "632"}
WAREHOUSE_TYPES = ["warehouse", "retail_store"]


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _context(doc):
    flags = doc.get("flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return (flags or {}).get("create_context") or {}


def _has_field(doctype, fieldname):
    return bool(frappe.get_meta(doctype).has_field(fieldname))


def _marked(doctype):
    return {"deletion_mark": 0} if _has_field(doctype, "deletion_mark") else {}


def _account_allowed(account, purpose):
    prefixes = ACCOUNT_PREFIXES.get(purpose)
    return bool(prefixes) and bool(account) and str(account).startswith(prefixes)


def _object_type_allowed(object_type, purpose):
    return object_type in OBJECT_TYPES.get(purpose, ())


@on_create(DOCTYPE)
def on_create_mapping(doc):
    context = _context(doc)
    purpose = context.get("account_purpose") or "stock"
    doc.account_purpose = purpose
    doc.organization = None
    object_type, obj = context.get("object_type"), context.get("object")
    if object_type and obj and _object_type_allowed(object_type, purpose):
        doc.object_type = object_type
        doc.object = obj
    doc.expense_element = "other" if purpose == "income_expense" else None


@on_copy(DOCTYPE)
def on_copy_mapping(doc, source):
    for name in (
        "account_purpose", "organization", "object_type", "object",
        "warehouse", "account", "currency_account", "expense_element",
    ):
        doc.set(name, _get(source, name))


@on_change(DOCTYPE, "account_purpose")
def on_change_purpose(doc, row=None):
    purpose = _get(doc, "account_purpose")
    if _get(doc, "object") and not _object_type_allowed(_get(doc, "object_type"), purpose):
        doc.object = None
        doc.object_type = None
    if purpose not in STOCK:
        doc.warehouse = None
    if purpose not in CURRENCY_PURPOSES:
        doc.currency_account = None
    if purpose != "income_expense":
        doc.expense_element = None
    elif not _get(doc, "expense_element"):
        doc.expense_element = "other"
    if _get(doc, "account") and not _account_allowed(doc.account, purpose):
        doc.account = None
        doc.currency_account = None


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    organization, warehouse = _get(doc, "organization"), _get(doc, "warehouse")
    if not warehouse or not _has_field("Business Unit", "organization"):
        return
    owner = frappe.db.get_value("Business Unit", warehouse, "organization")
    if organization and owner and owner != organization:
        doc.warehouse = None


@on_change(DOCTYPE, "account")
def on_change_account(doc, row=None):
    if _get(doc, "account_purpose") != "settlements":
        return
    counterpart = CURRENCY_COUNTERPART.get(_get(doc, "account"))
    doc.currency_account = counterpart if counterpart and frappe.db.exists("Ledger Account", counterpart) else None


def _filters_for(purpose, object_type):
    """Filters of the object DocType: only the elements fit for the purpose, not marked for deletion."""
    filters = _marked(object_type)
    if object_type == "Item":
        filters["item_type"] = ["in", ["stock", "service", "work"] if purpose in ("revenue", "cost_of_sales") else ["stock"]]
    elif object_type == "Business Unit":
        filters["unit_type"] = "department"
    elif object_type == "Earning Deduction Kind":
        filters["earning_class"] = "accrual"
    return filters


@choice(DOCTYPE, "object")
def object_choice(doc, row=None):
    purpose, object_type = _get(doc, "account_purpose"), _get(doc, "object_type")
    if not _object_type_allowed(object_type, purpose):
        return {"name": ["in", [""]]}
    return _filters_for(purpose, object_type)


@choice(DOCTYPE, "object_type")
def object_type_choice(doc, row=None):
    return {"name": ["in", list(OBJECT_TYPES.get(_get(doc, "account_purpose"), ())) or [""]]}


@choice(DOCTYPE, "warehouse")
def warehouse_choice(doc, row=None):
    return {"unit_type": ["in", WAREHOUSE_TYPES], **_marked("Business Unit")}


def _allowed_organizations():
    """The organizations the session user may use (User Permission); None when not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    return [entry.get("doc") for entry in entries] if entries else None


@choice(DOCTYPE, "organization")
def organization_choice(doc, row=None):
    filters = _marked("Organization")
    allowed = _allowed_organizations()
    if allowed is not None:
        filters["name"] = ["in", allowed or [""]]
    return filters


@choice(DOCTYPE, "account")
def account_choice(doc, row=None):
    purpose = _get(doc, "account_purpose")
    prefixes = ACCOUNT_PREFIXES.get(purpose, ())
    names = [
        name
        for name in frappe.get_all(
            "Ledger Account", filters={"is_group": 0, "off_balance": 0, "deletion_mark": 0}, pluck="name"
        )
        if str(name).startswith(prefixes)
    ]
    return {"name": ["in", names or [""]]}


@choice(DOCTYPE, "currency_account")
def currency_account_choice(doc, row=None):
    names = [
        name
        for name in frappe.get_all(
            "Ledger Account", filters={"currency_accounting": 1, "is_group": 0, "deletion_mark": 0}, pluck="name"
        )
        if str(name).startswith(CURRENCY_ACCOUNT_PREFIXES)
    ]
    return {"name": ["in", names or [""]]}
