# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Debt Offset: «При створенні», «При копіюванні», «При зміні», choices and visibility of the header — number, date,
operation kind, organization, counterparty, basis, responsible, comment (VZR-020).

Source of truth: docs/взаєморозрахунки/взаємозалік.md (section «Поведінка полів › Шапка»).
The server checks are in debt_offset_header_checks.py; `second_organization` and `second_counterparty` are VZR-021,
the rows of the tables and algorithm A1 (`recalc_amounts`) are VZR-022, the period and access checks are VZR-024.
"""

import frappe
from frappe.utils import getdate

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create

DOCTYPE = "Debt Offset"
TABLES = ("customer_debts", "supplier_debts", "debt_transfers", "advance_rows")
CONTRACT_TABLES = ("customer_debts", "supplier_debts", "debt_transfers", "advance_rows")
CLEARED_ON_KIND = ("second_organization", "second_counterparty")
CLEAR_TEXT = "Таблиці будуть очищені"
KIND_OPTIONS = {"inter_organization": "use_multiple_organizations", "advance_offset": "use_contracts"}


def _get(doc, key, default=None):
    if isinstance(doc, dict):
        return doc.get(key, default)
    value = doc.get(key)
    return default if value is None else value


def _set(doc, key, value):
    if isinstance(doc, dict):
        doc[key] = value
    else:
        doc.set(key, value)


def _setting(fieldname):
    """A constant of BeeOne Settings; None when the setting does not exist."""
    from beeone_app.company.settings import get_setting

    try:
        return get_setting(fieldname)
    except Exception:
        return None


def _rows(doc, tables=TABLES):
    return [row for table in tables for row in (_get(doc, table, []) or [])]


def _user_organization():
    """The main organization of the user, otherwise the only one in the base, otherwise empty."""
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    from beeone_app.company.settings import single_value

    return single_value("organization")


def _user_employee():
    return frappe.db.get_value("Employee", {"user": frappe.session.user, "deletion_mark": 0}, "name")


def _date(doc):
    return str(_get(doc, "posting_date") or frappe.utils.today())[:10]


def _clear_tables(doc, tables):
    for table in tables:
        if isinstance(doc, dict):
            doc[table] = []
        else:
            doc.set(table, [])


def _recalc_amounts(doc):
    """Algorithm A1 (VZR-022) on the new date; a no-op until the function of VZR-022 exists."""
    try:
        from beeone_app.settlements.doctype.debt_offset.debt_offset_amounts import recalc_amounts
    except ImportError:
        return
    recalc_amounts(doc)


def option_enabled(kind):
    """True when the functional option the operation kind needs is on (kinds without an option are always on)."""
    option = KIND_OPTIONS.get(kind)
    return not option or bool(_setting(option))


# ---------------------------------------------------------------- on create / on copy


@on_create(DOCTYPE)
def on_create_header(doc):
    _set(doc, "name", None)
    _set(doc, "posting_date", frappe.utils.nowdate())
    _set(doc, "posting_time", frappe.utils.nowtime())
    _set(doc, "operation_kind", "counter_claims")
    if not _get(doc, "organization"):
        _set(doc, "organization", _user_organization())
    if not _get(doc, "responsible"):
        _set(doc, "responsible", _user_employee())
    _set(doc, "basis", None)


@on_copy(DOCTYPE)
def on_copy_header(doc, source):
    # operation_kind, organization, counterparty and comment stay as in the original
    _set(doc, "name", None)
    _set(doc, "posting_date", frappe.utils.nowdate())
    _set(doc, "posting_time", frappe.utils.nowtime())


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    if _rows(doc):
        confirm("Дата змінилася. Перерахувати суми за курсами на нову дату?")
        _recalc_amounts(doc)


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    if _rows(doc):
        confirm(CLEAR_TEXT)
    _clear_tables(doc, TABLES)
    for fieldname in CLEARED_ON_KIND:
        _set(doc, fieldname, None)
    _set(doc, "document_amount", 0)
    if _get(doc, "operation_kind") == "debt_transfer":
        _set(doc, "counterparty", None)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    if _rows(doc, CONTRACT_TABLES):
        confirm(CLEAR_TEXT)
    _clear_tables(doc, CONTRACT_TABLES)
    if _get(doc, "operation_kind") == "inter_organization":
        _set(doc, "second_organization", None)


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    counterparty = _get(doc, "counterparty")
    if not counterparty:
        return
    foreign = {}
    for table in CONTRACT_TABLES:
        for row_ in _get(doc, table, []) or []:
            contract = _get(row_, "contract")
            if contract and frappe.db.get_value("Counterparty Contract", contract, "counterparty") != counterparty:
                foreign.setdefault(table, []).append(row_)
    if not foreign:
        return
    confirm(CLEAR_TEXT)
    for table, rows in foreign.items():
        keep = [r for r in _get(doc, table, []) if all(r is not x for x in rows)]
        if isinstance(doc, dict):
            doc[table] = keep
        else:
            doc.set(table, keep)


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "organization")
def organization_choice(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "counterparty", message="Контрагент „{значення}“ не підходить для взаємозаліку")
def counterparty_choice(doc, row=None):
    filters = {"deletion_mark": 0, "is_group": 0}
    if _get(doc, "operation_kind") == "counter_claims":
        filters.update({"is_customer": 1, "is_supplier": 1})
    return filters


@choice(DOCTYPE, "responsible", message="Співробітник „{значення}“ не належить організації документа")
def responsible_choice(doc, row=None):
    filters = {"deletion_mark": 0}
    if _get(doc, "organization"):
        filters["organization"] = _get(doc, "organization")
    return filters


def operation_kind_choice(doc):
    """The operation kinds available by the functional options (a `@choice` of a Select field)."""
    return [kind for kind in ("counter_claims", "debt_transfer", "advance_offset", "inter_organization")
            if option_enabled(kind)]


# ---------------------------------------------------------------- availability


def _period_closed(doc):
    """True when the date of the document is within a period closed by a Period Lock record."""
    organization = _get(doc, "organization")
    records = []
    if organization:
        records = frappe.get_all("Period Lock", filters={"organization": organization}, pluck="lock_date")
    if not records:
        records = frappe.get_all("Period Lock", filters=[["organization", "is", "not set"]], pluck="lock_date")
    day = getdate(_date(doc))
    return any(getdate(value) >= day for value in records if value)


def field_state(doc, field):
    """Availability of a header field: {"read_only": bool, "hidden": bool}."""
    from beeone_app.company.settings import is_enabled

    read_only = hidden = False
    if field == "organization":
        hidden = not is_enabled("use_multiple_organizations")
    elif field == "counterparty":
        hidden = _get(doc, "operation_kind") == "debt_transfer"
    elif field == "posting_date":
        read_only = _period_closed(doc)
    elif field in ("name", "document_amount"):
        read_only = True
    return {"read_only": read_only, "hidden": hidden}
