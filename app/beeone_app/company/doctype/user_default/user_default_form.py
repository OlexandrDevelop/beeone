# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KOM-161: User Default form behaviour — initial values of a new record and field visibility.

Source: docs/компанія/налаштування-користувачів.md (Хто пише › Системне заповнення; Поведінка полів › Заповнення при створенні).
KOM-162: cascade on organization change and copy of a record; checks and choice filters are KOM-163.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "User Default"

CASH_ROLES = ("Касир", "Бухгалтер", "Бухгалтер-обліковець", "Керівник")
BANK_ROLES = ("Бухгалтер", "Бухгалтер-обліковець", "Керівник")
PURCHASES_MODULE = "Purchases"


def _context(doc):
    flags = doc.get("flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return (flags or {}).get("create_context") or {}


def _is_administrator(user):
    from beeone_app.company.doctype.user_default.user_default import _sees_all

    return _sees_all(user)


def _initial_user(doc):
    """The current user; the administrator opens the form from the card of another user (filters.user)."""
    user = frappe.session.user
    requested = (_context(doc).get("user") or None)
    if requested and _is_administrator(user):
        return requested
    return user


def _setting(name):
    from beeone_app.company.settings import get_setting

    return get_setting(name) or None


def _organization_value(organization, fieldname):
    if not organization:
        return None
    return frappe.db.get_value("Organization", organization, fieldname) or None


def _single_organization():
    from beeone_app.company.settings import _single_organization as single

    return single()


def _unit_value(kind):
    """The only unit of the kind, else the constant default_<kind>, else empty."""
    from beeone_app.company.settings import single_value

    return single_value(kind) or None


@on_create(DOCTYPE)
def on_create_user_default(doc):
    doc.user = _initial_user(doc)
    organization = _single_organization()
    doc.organization = organization
    doc.warehouse = _unit_value("warehouse")
    doc.department = _unit_value("department")
    doc.cash_box = _organization_value(organization, "main_cash_box")
    doc.bank_account = _organization_value(organization, "main_bank_account")
    doc.sale_price_type = _setting("default_sales_price_type")
    doc.purchase_price_type = _setting("default_purchase_price_type")
    doc.currency = None
    doc.ask_price_refill = 1


COPY_FIELDS = (
    "organization",
    "warehouse",
    "department",
    "cash_box",
    "bank_account",
    "sale_price_type",
    "purchase_price_type",
    "currency",
    "ask_price_refill",
)
CLEARED_MESSAGE = "Bank account and cash box cleared: they belong to another organization"


def _get(doc, key):
    value = doc.get(key) if hasattr(doc, "get") else getattr(doc, key, None)
    return value or None


def _bank_account_organization(bank_account):
    values = frappe.db.get_value("Bank Account", bank_account, ["owner_type", "owner"], as_dict=True)
    if not values or values.owner_type != "organization":
        return None
    return values.owner


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """Bank account, then cash box: foreign ones are cleared and the main ones of the new organization are offered."""
    organization = _get(doc, "organization")
    if not organization:
        return
    cleared = False
    bank_account = _get(doc, "bank_account")
    if bank_account and _bank_account_organization(bank_account) != organization:
        bank_account = None
        cleared = True
    cash_box = _get(doc, "cash_box")
    if cash_box and frappe.db.get_value("Cash Box", cash_box, "organization") != organization:
        cash_box = None
        cleared = True
    doc.bank_account = bank_account or _organization_value(organization, "main_bank_account")
    doc.cash_box = cash_box or _organization_value(organization, "main_cash_box")
    if cleared:
        frappe.msgprint(frappe._(CLEARED_MESSAGE), indicator="orange")


@on_copy(DOCTYPE)
def on_copy_user_default(doc, source):
    """The receiver is chosen by the user; resources come from the original."""
    doc.user = None
    for field in COPY_FIELDS:
        doc.set(field, source.get(field) if hasattr(source, "get") else getattr(source, field, None))


def _roles(user=None):
    return set(frappe.get_roles(user or frappe.session.user))


def _has_any_role(roles, user=None):
    user = user or frappe.session.user
    return user == "Administrator" or bool(_roles(user) & set(roles))


def _price_types_enabled():
    """use_price_types is named by the docs but is not yet a field of BeeOne Settings: absent means price types are kept."""
    if not frappe.get_meta("BeeOne Settings").has_field("use_price_types"):
        return True
    from beeone_app.company.settings import is_enabled

    return is_enabled("use_price_types")


def _purchases_blocked(user=None):
    user = user or frappe.session.user
    if user == "Administrator":
        return False
    return PURCHASES_MODULE in (frappe.get_user(user).get_blocked_modules() or [])


def field_state(doc, field):
    """Availability of a form field: {"read_only": bool, "hidden": bool}; hiding never clears the value."""
    from beeone_app.company.settings import is_enabled, show_department_field, show_warehouse_field

    read_only = hidden = False
    if field == "user":
        read_only = True
    elif field == "organization":
        hidden = not is_enabled("use_multiple_organizations")
    elif field == "warehouse":
        hidden = not show_warehouse_field()
    elif field == "department":
        hidden = not show_department_field()
    elif field == "cash_box":
        hidden = not _has_any_role(CASH_ROLES)
    elif field == "bank_account":
        hidden = not _has_any_role(BANK_ROLES)
    elif field == "sale_price_type":
        hidden = not _price_types_enabled()
    elif field == "purchase_price_type":
        hidden = not _price_types_enabled() or _purchases_blocked()
    elif field == "currency":
        hidden = not is_enabled("use_multi_currency")
    return {"read_only": read_only, "hidden": hidden}


def read_only_fields(doc):
    return ["user"]


# ---------------------------------------------------------------- choices (KOM-163)


def _target_user(doc):
    return _get(doc, "user") or frappe.session.user


def _allowed(doc, doctype):
    from beeone_app.company.doctype.user_default.user_default import permitted_names

    return permitted_names(_target_user(doc), doctype)


def _allowed_organizations(doc):
    allowed = _allowed(doc, "Organization")
    if allowed is not None:
        return allowed
    return frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name")


@choice(DOCTYPE, "user", message="Користувач „{значення}“ не підходить для налаштувань")
def user_choice(doc, row=None):
    existing = frappe.get_all(DOCTYPE, pluck="name")
    own = _get(doc, "name")
    if _get(doc, "__islocal") or not own or own not in existing:
        filters = {"enabled": 1, "name": ["not in", existing or [""]]}
        # The automatic record of a new user (KOM-164) is created for disabled users too.
        if getattr(getattr(doc, "flags", None), "system_create", False):
            filters.pop("enabled")
        return filters
    return {"name": ["not in", [name for name in existing if name != own] or [""]]}


@choice(DOCTYPE, "organization")
def organization_choice(doc, row=None):
    filters = {"deletion_mark": 0}
    allowed = _allowed(doc, "Organization")
    if allowed is not None:
        filters["name"] = ["in", allowed or [""]]
    return filters


@choice(DOCTYPE, "warehouse", message="Структурна одиниця „{значення}“ не є складом")
def warehouse_choice(doc, row=None):
    filters = {"unit_type": ["in", ["warehouse", "retail_store"]], "is_group": 0, "deletion_mark": 0}
    allowed = _allowed(doc, "Business Unit")
    if allowed is not None:
        filters["name"] = ["in", allowed or [""]]
    return filters


@choice(DOCTYPE, "department", message="Структурна одиниця „{значення}“ не є підрозділом")
def department_choice(doc, row=None):
    return {"unit_type": "department", "deletion_mark": 0}


@choice(DOCTYPE, "cash_box", message="Каса „{значення}“ не належить організації")
def cash_box_choice(doc, row=None):
    organization = _get(doc, "organization")
    return {
        "organization": organization or ["in", _allowed_organizations(doc) or [""]],
        "deletion_mark": 0,
    }


@choice(DOCTYPE, "bank_account", message="Банківський рахунок „{значення}“ не належить організації")
def bank_account_choice(doc, row=None):
    organization = _get(doc, "organization")
    return {
        "owner_type": "organization",
        "owner": organization or ["in", _allowed_organizations(doc) or [""]],
        "is_closed": 0,
        "deletion_mark": 0,
    }


@choice(DOCTYPE, "sale_price_type", message="Вид цін „{значення}“ не призначений для продажу")
def sale_price_type_choice(doc, row=None):
    return {"for_sale": 1, "disabled": 0}


@choice(DOCTYPE, "purchase_price_type", message="Вид цін „{значення}“ не призначений для закупівлі")
def purchase_price_type_choice(doc, row=None):
    return {"for_purchase": 1, "disabled": 0}
