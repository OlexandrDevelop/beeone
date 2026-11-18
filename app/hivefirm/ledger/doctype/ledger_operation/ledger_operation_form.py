# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Ledger Operation: behaviour of the header — date, organization, operation content, responsible, author (BUH-100).

Source: docs/бухоблік/операція-бухгалтерська.md (Нумерація і дата; Поведінка полів › Шапка).
Rows of «Проводки» are BUH-101…; checks at posting are BUH-104.
"""

import frappe
from frappe.utils import formatdate, getdate

from hivefirm.core.choice import choice
from hivefirm.core.forms import on_change, on_copy, on_create

DOCTYPE = "Ledger Operation"
RECENT_LIMIT = 20
MAX_SUBCONTO = 3
SIDES = ("dr", "cr")
# subconto of these kinds belong to an organization (cash boxes, bank accounts, contracts)
ORGANIZATION_SUBCONTO = ("Counterparty Contract", "Bank Account", "Cash Box", "POS Register")


def _get(doc, key):
    return doc.get(key) if hasattr(doc, "get") else getattr(doc, key, None)


def _set(doc, key, value):
    if isinstance(doc, dict):
        doc[key] = value
    else:
        doc.set(key, value)


def _rows(doc):
    return list(_get(doc, "entries") or [])


def _date(doc):
    return str(_get(doc, "posting_date") or frappe.utils.today())[:10]


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def current_employee():
    """Not dismissed employee of the current user, or None."""
    return frappe.db.get_value("Employee", {"user": frappe.session.user, "state": ["!=", "dismissed"]}, "name")


def default_organization():
    """The main organization of the user, otherwise the only organization of the base."""
    organization = _user_default("organization")
    if organization:
        return organization
    found = frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name", limit=2, ignore_permissions=True)
    return found[0] if len(found) == 1 else None


# ---------------------------------------------------------------- on create / on copy


def _reset_header(doc):
    _set(doc, "posting_date", frappe.utils.nowdate())
    _set(doc, "posting_time", frappe.utils.nowtime())
    _set(doc, "owner", frappe.session.user)
    _set(doc, "responsible", current_employee())


@on_create(DOCTYPE)
def on_create_header(doc):
    _reset_header(doc)
    _set(doc, "organization", default_organization())


@on_copy(DOCTYPE)
def on_copy_header(doc, source):
    """Date and time, author and responsible are the current ones; organization, content, comment, rows stay."""
    _set(doc, "name", None)
    _reset_header(doc)


# ---------------------------------------------------------------- on change


def _warn(text):
    frappe.msgprint(text, indicator="orange", alert=True)


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    organization = _get(doc, "organization")
    if not organization or not _get(doc, "posting_date"):
        return
    from hivefirm.ledger.policy import ledger_enabled_on

    if not ledger_enabled_on(organization, _date(doc)):
        _warn(f"Організація «{organization}» не веде бухоблік на {formatdate(getdate(_date(doc)), 'dd.MM.yyyy')}")


def _foreign_subconto_rows(doc):
    """Rows with the subconto of a cash box, a bank account or a contract."""
    return [row for row in _rows(doc) if _has_organization_subconto(row)]


def _subconto_doctype(row, side, number):
    """DocType of the subconto value: the row's own, otherwise that of its kind."""
    doctype = _get(row, f"subconto_{side}_doctype_{number}")
    kind = _get(row, f"subconto_{side}_kind_{number}")
    if not doctype and kind:
        doctype = frappe.db.get_value("Subconto Kind", kind, "reference_doctype")
    return doctype


def _has_organization_subconto(row):
    return any(
        _get(row, f"subconto_{side}_{number}") and _subconto_doctype(row, side, number) in ORGANIZATION_SUBCONTO
        for side in SIDES
        for number in range(1, MAX_SUBCONTO + 1)
    )


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """The number is reassigned at saving; the subconto are kept and only reported."""
    if _foreign_subconto_rows(doc):
        _warn("Перевірте субконто: вони могли належати попередній організації")


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "organization", message="Організація «{значення}» недоступна для вибору")
def organization_choice(doc, row=None):
    from hivefirm.ledger.policy import organizations_with_ledger

    # the RLS of the user is applied to the link query itself; deletion_mark has a permlevel, so the names are listed
    allowed = organizations_with_ledger(_date(doc))
    marked = set(frappe.get_all("Organization", filters={"deletion_mark": 1}, pluck="name", ignore_permissions=True))
    return {"name": ["in", [name for name in allowed if name not in marked] or [""]]}


@choice(DOCTYPE, "responsible", message="Співробітник «{значення}» не підходить для вибору")
def responsible_choice(doc, row=None):
    filters = {"state": ["!=", "dismissed"], "deletion_mark": 0}
    if _get(doc, "organization"):
        filters["organization"] = _get(doc, "organization")
    return filters


# ---------------------------------------------------------------- operation content, visibility


@frappe.whitelist()
def recent_contents():
    """The last 20 different contents of the operations of the current user, the newest first."""
    rows = frappe.get_all(
        DOCTYPE,
        filters={"owner": frappe.session.user, "operation_content": ["is", "set"]},
        fields=["operation_content"],
        order_by="creation desc, name desc",
        limit=RECENT_LIMIT * 5,
    )
    result = []
    for row in rows:
        if row.operation_content not in result:
            result.append(row.operation_content)
        if len(result) == RECENT_LIMIT:
            break
    return result


def organization_count():
    return frappe.db.count("Organization", {"deletion_mark": 0})


def visible_fields(doc) -> set:
    """`organization` is shown when the base has more than one organization."""
    return {"organization"} if organization_count() > 1 else set()
