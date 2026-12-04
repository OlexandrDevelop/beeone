# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Form handlers of the Employee identity fields (ZAR-009).

Source of truth: docs/зарплата/співробітники.md, «Поведінка полів › Шапка»
(Табельний номер, Фізична особа, Організація, Тип зайнятості).
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_create

DOCTYPE = "Employee"
HR_RIGHT = "Керування кадровими даними"
USER_RIGHT = "Керування користувачами"
DELETION_RIGHT = "Позначення на видалення"
DEFAULT_EMPLOYMENT_TYPE = "main"
DEFAULT_PAYOUT_METHOD = "cash"
ADMIN_ROLES = {"System Manager", "Administrator", "Адміністратор"}


def _is_new(doc):
    if hasattr(doc, "is_new"):
        return bool(doc.is_new())
    return not doc.get("creation")


def can_edit_number(user=None):
    return HR_RIGHT in set(frappe.get_roles(user))


def has_right(right, user=None) -> bool:
    user = user or frappe.session.user
    return user == "Administrator" or bool(({right} | ADMIN_ROLES) & set(frappe.get_roles(user)))


def _default_organization():
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    found = frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name", limit=2, ignore_permissions=True)
    return found[0] if len(found) == 1 else None


@on_create(DOCTYPE)
def on_create_employee(doc):
    """Number is empty until the first save; the organization is the user's main one."""
    doc.employee_number = None
    doc.individual = None
    doc.organization = _default_organization()
    doc.employment_type = DEFAULT_EMPLOYMENT_TYPE
    doc.payout_method = DEFAULT_PAYOUT_METHOD
    doc.iban = None
    doc.user = None
    doc.comment = None
    doc.deletion_mark = 0


@choice(DOCTYPE, "individual", message="Фізична особа „{значення}“ позначена на видалення")
def choose_individual(doc, row=None):
    return {}


@choice(DOCTYPE, "organization", message="Організація „{значення}“ позначена на видалення")
def choose_organization(doc, row=None):
    return {}


def fill_from_individual(doc):
    """Hook for payout_method / iban from the individual's data; the individual has no such
    fields yet (added by ZAR-010), so the default `cash` stays."""


@on_change(DOCTYPE, "individual")
def on_change_individual(doc, row=None):
    fill_from_individual(doc)


def read_only_fields(doc):
    """individual and organization after the first save, employment_type after the first hire,
    employee_number without the right «Керування кадровими даними»."""
    fields = []
    if not has_right(USER_RIGHT):
        fields.append("user")
    if not has_right(DELETION_RIGHT):
        fields.append("deletion_mark")
    if not _is_new(doc):
        fields += ["individual", "organization"]
    if (doc.get("state") or "not_hired") != "not_hired":
        fields.append("employment_type")
    if not can_edit_number():
        fields.append("employee_number")
    return fields


def visible_fields(doc) -> set:
    from beeone_app.company.settings import is_enabled

    fields = {"organization"} if is_enabled("use_multiple_organizations") else set()
    if doc.get("payout_method") == "card":
        fields.add("iban")
    return fields


def mandatory_fields(doc) -> set:
    return {"iban"} if doc.get("payout_method") == "card" else set()


@on_change(DOCTYPE, "payout_method")
def on_change_payout_method(doc, row=None):
    """Cash clears the IBAN after confirmation; a refusal keeps `card` (the form restores it)."""
    if doc.get("payout_method") == "cash" and doc.get("iban"):
        confirm("Очистити IBAN?")
        doc.iban = None


@choice(DOCTYPE, "user", message="Користувач „{значення}“ уже зв'язаний з іншим співробітником")
def choose_user(doc, row=None):
    """Users not linked to another employee."""
    linked = frappe.get_all(
        "Employee",
        filters={"user": ("is", "set"), "name": ("!=", doc.get("name") or "")},
        pluck="user",
        ignore_permissions=True,
    )
    return {"name": ("not in", linked)} if linked else {}


@frappe.whitelist()
def find_user_by_email(individual):
    """User whose e-mail equals an e-mail of the individual's contact information, or None."""
    emails = frappe.get_all(
        "Contact Info",
        filters={"owner_type": "individual", "owner": individual, "type": "email"},
        pluck="presentation",
        order_by="line_no",
        ignore_permissions=True,
    )
    for email in emails:
        email = (email or "").strip()
        if email and (found := frappe.db.get_value("User", {"email": email}, "name")):
            return found
    return None
