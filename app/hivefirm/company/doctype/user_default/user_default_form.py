# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KOM-161: User Default form behaviour — initial values of a new record and field visibility.

Source: docs/компанія/налаштування-користувачів.md (Хто пише › Системне заповнення; Поведінка полів › Заповнення при створенні).
Cascade on organization change and copying are KOM-162; checks are KOM-163.
"""

import frappe

from hivefirm.core.forms import on_create

DOCTYPE = "User Default"

CASH_ROLES = ("Касир", "Бухгалтер", "Бухгалтер-обліковець", "Керівник")
BANK_ROLES = ("Бухгалтер", "Бухгалтер-обліковець", "Керівник")
PURCHASES_MODULE = "Purchases"


def _context(doc):
    flags = doc.get("flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return (flags or {}).get("create_context") or {}


def _is_administrator(user):
    from hivefirm.company.doctype.user_default.user_default import _sees_all

    return _sees_all(user)


def _initial_user(doc):
    """The current user; the administrator opens the form from the card of another user (filters.user)."""
    user = frappe.session.user
    requested = (_context(doc).get("user") or None)
    if requested and _is_administrator(user):
        return requested
    return user


def _setting(name):
    from hivefirm.company.settings import get_setting

    return get_setting(name) or None


def _organization_value(organization, fieldname):
    if not organization:
        return None
    return frappe.db.get_value("Organization", organization, fieldname) or None


def _single_organization():
    from hivefirm.company.settings import _single_organization as single

    return single()


def _unit_value(kind):
    """The only unit of the kind, else the constant default_<kind>, else empty."""
    from hivefirm.company.settings import single_value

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


def _roles(user=None):
    return set(frappe.get_roles(user or frappe.session.user))


def _has_any_role(roles, user=None):
    user = user or frappe.session.user
    return user == "Administrator" or bool(_roles(user) & set(roles))


def _price_types_enabled():
    """use_price_types is named by the docs but is not yet a field of HiveFirm Settings: absent means price types are kept."""
    if not frappe.get_meta("HiveFirm Settings").has_field("use_price_types"):
        return True
    from hivefirm.company.settings import is_enabled

    return is_enabled("use_price_types")


def _purchases_blocked(user=None):
    user = user or frappe.session.user
    if user == "Administrator":
        return False
    return PURCHASES_MODULE in (frappe.get_user(user).get_blocked_modules() or [])


def field_state(doc, field):
    """Availability of a form field: {"read_only": bool, "hidden": bool}; hiding never clears the value."""
    from hivefirm.company.settings import is_enabled, show_department_field, show_warehouse_field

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
