# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Opening Balance Entry (KOM-215): form commands by state and role.

Source: docs/компанія/введення-початкових-залишків.md (Статуси, Введення на підставі, Права).
States are the `docstatus` mechanism: draft (0) and posted (1); the state «Скасований» is not used.
The rights of roles are the permissions of the DocType (KOM-021); the restriction by organizations and
warehouses is the standard User Permission on the link fields `organization` and `business_unit`,
applied by `frappe.has_permission` below.
"""

import frappe
from frappe import _

from beeone_app.company.settings import posted_edit_allowed

DOCTYPE = "Opening Balance Entry"

# command -> label (translated by command_labels)
COMMANDS = {
    "post_and_close": "Провести і закрити",
    "save": "Записати",
    "post": "Провести",
    "unpost": "Скасувати проведення",
    "print": "Друк",
    "movements": "Рухи документа",
}


def _allowed(doc, ptype, user) -> bool:
    return bool(frappe.has_permission(DOCTYPE, ptype, doc=doc, user=user))


def _load(doc):
    if isinstance(doc, str):
        return frappe.get_doc(DOCTYPE, doc)
    return doc


def available_commands(doc, user=None) -> list[str]:
    """Commands of the form available to the user for the document, in the order of the form."""
    doc = _load(doc)
    user = user or frappe.session.user
    if doc.is_new() or not doc.name or not frappe.db.exists(DOCTYPE, doc.name):
        # not saved yet: only the record is possible
        return ["save"] if _allowed(doc, "create", user) else []
    if not _allowed(doc, "read", user):
        return []
    result = []
    if doc.docstatus == 0:
        if _allowed(doc, "write", user):
            result.append("save")
        if _allowed(doc, "submit", user):
            result += ["post", "post_and_close"]
    elif doc.docstatus == 1:
        if posted_edit_allowed() and _allowed(doc, "write", user):
            result.append("save")
        if _allowed(doc, "cancel", user):
            result.append("unpost")
    else:
        return []
    if _allowed(doc, "print", user):
        result.append("print")
    if doc.docstatus == 1:
        result.append("movements")
    return result


@frappe.whitelist()
def get_available_commands(name=None) -> list[str]:
    """Commands of the form for the current user; a new document has only `save`."""
    if not name:
        return available_commands(frappe.new_doc(DOCTYPE))
    return available_commands(frappe.get_doc(DOCTYPE, name))


@frappe.whitelist()
def command_labels() -> dict:
    return {command: _(label) for command, label in COMMANDS.items()}
