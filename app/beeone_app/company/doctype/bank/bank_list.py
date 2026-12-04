# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KOM-041: Bank list and select form data (docs/компанія/банки.md, «Форми»)."""

import frappe
from frappe import _

from beeone_app.company.settings import ADMIN_ROLE

DOCTYPE = "Bank"
LINK_LIMIT = 20
COLUMNS = (
    ("mfo", "МФО"),
    ("title", "Найменування"),
    ("city", "Місто"),
    ("swift", "SWIFT"),
    ("is_active", "Діючий"),
)
CHOICE_COLUMNS = (("title", "Найменування"), ("mfo", "МФО"), ("city", "Місто"))
COMMANDS = (("Оновити з класифікатора", (ADMIN_ROLE,)),)


def columns():
    return [{"fieldname": f, "label": _(label)} for f, label in COLUMNS]


def choice_columns():
    return [{"fieldname": f, "label": _(label)} for f, label in CHOICE_COLUMNS]


def default_filters():
    """«Лише діючі» is on by default."""
    return {"is_active": 1}


def _search_filters(txt):
    txt = (txt or "").strip()
    if not txt:
        return []
    return [[DOCTYPE, "mfo", "like", f"%{txt}%"], [DOCTYPE, "title", "like", f"%{txt}%"]]


@frappe.whitelist()
def get_list_data(only_active=1, txt=None):
    """Rows of the list sorted by title; search by MFO or title; «Лише діючі» by default."""
    kwargs = {"fields": ["name", "mfo", "title", "city", "swift", "is_active", "deletion_mark"]}
    filters = default_filters() if int(only_active or 0) else {}
    data = frappe.get_all(
        DOCTYPE,
        filters=filters,
        or_filters=_search_filters(txt) or None,
        order_by="title asc",
        **kwargs,
    )
    return {"columns": columns(), "data": data}


def can_update(user=None):
    user = user or frappe.session.user
    return user == "Administrator" or ADMIN_ROLE in frappe.get_roles(user)


@frappe.whitelist()
def get_commands():
    """List commands with their availability for the current user."""
    return [
        {"label": label, "roles": list(roles), "available": can_update()} for label, roles in COMMANDS
    ]


@frappe.whitelist()
def get_link_data(txt=None, for_new_account=False, limit=LINK_LIMIT):
    """Select form: title, MFO, city; an exact MFO match first, then MFO prefix, then title.

    for_new_account keeps only active banks; marked for deletion are never offered.
    """
    txt = (txt or "").strip()
    limit = int(limit or LINK_LIMIT)
    base = {"deletion_mark": 0}
    if frappe.utils.cint(for_new_account):
        base["is_active"] = 1
    fields = ["name", "title", "mfo", "city"]
    rows, seen = [], set()
    steps = [{}] if not txt else [
        {"mfo": txt},
        {"mfo": ["like", f"{txt}%"]},
        {"title": ["like", f"%{txt}%"]},
        {"swift": ["like", f"{txt}%"]},
        {"edrpou": txt},
    ]
    for extra in steps:
        for row in frappe.get_all(
            DOCTYPE, filters={**base, **extra}, fields=fields, order_by="title asc", limit=limit
        ):
            if row["name"] not in seen:
                seen.add(row["name"])
                rows.append(row)
    return [
        {
            **row,
            "value": row["name"],
            "description": f"{row['mfo']} {row['city'] or ''}".strip(),
            "label": f"{row['title']} (МФО {row['mfo']})",
        }
        for row in rows[:limit]
    ]


@frappe.whitelist()
def get_choice_data(for_new_account=0):
    """Picker metadata for the client: columns and filters."""
    filters = {"deletion_mark": 0}
    if frappe.utils.cint(for_new_account):
        filters["is_active"] = 1
    return {"columns": choice_columns(), "filters": filters}
