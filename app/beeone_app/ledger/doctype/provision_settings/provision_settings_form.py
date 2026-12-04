# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Provision Settings: «При створенні», «При зміні», visibility, the command «Заповнити простроченою заборгованістю» (BUH-216).

Source of truth: docs/бухоблік/налаштування-резервів.md (section «Поведінка полів»).
Structure: BUH-215; choices, checks and forms: BUH-217.
"""

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

import frappe
from frappe.utils import getdate, nowdate

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_create
from beeone_app.ledger.doctype.provision_settings.provision_settings import bad_debt_reserve_created, default_classes

DOCTYPE = "Provision Settings"
DEBTS = "doubtful_debts"
CUSTOMER_REGISTER = "Customer Settlements"
OPENING = "Opening Balance Entry"
DEFAULT_METHOD = "classification"
RELEASE_ITEM = "other_operating_income"
VACATION_ITEM = "payroll"
SSC_PARAMETER = "ssc_rate"
VACATION_GROUP = ("planned_vacation_pay_year", "planned_wage_fund_year", "ssc_rate", "vacation_expense_item")
ZERO = Decimal("0")


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _set(doc, key, value):
    if isinstance(doc, dict):
        doc[key] = value
    else:
        doc.set(key, value)


def _user_organization():
    """The main organization of the user (User Default), the constant default_organization is the fallback."""
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    from beeone_app.company.settings import get_setting

    return get_setting("default_organization")


def _predefined_item(predefined_id):
    """Income Expense Item by its predefined id; None when it does not exist."""
    return frappe.db.get_value("Income Expense Item", {"predefined_id": predefined_id, "deletion_mark": 0}, "name") or None


def _ssc_rate(organization):
    from beeone_app.company.tax_parameters import tax_parameter

    value = tax_parameter(SSC_PARAMETER, organization, nowdate())
    return float(value) if value is not None else None


# ---------------------------------------------------------------- «При створенні»


@on_create(DOCTYPE)
def on_create_settings(doc):
    organization = _user_organization() or None
    _set(doc, "organization", organization)
    _set(doc, "doubtful_method", DEFAULT_METHOD)
    _set(doc, "doubtful_coefficient", 0)
    _set(doc, "reserve_release_item", _predefined_item(RELEASE_ITEM))
    _set(doc, "vacation_reserve", 0)
    _set(doc, "planned_vacation_pay_year", 0)
    _set(doc, "planned_wage_fund_year", 0)
    _set(doc, "ssc_rate", _ssc_rate(organization))
    _set(doc, "vacation_expense_item", _predefined_item(VACATION_ITEM))
    _set(doc, "warranty_provision", 0)
    _set(doc, "warranty_expense_item", None)
    _set(doc, "classes", default_classes())


# ---------------------------------------------------------------- visibility


def field_state(doc, field):
    """Availability of a form field: {"read_only": bool, "hidden": bool}; hiding never clears the value."""
    hidden = False
    method = _get(doc, "doubtful_method")
    if field in ("doubtful_method", "doubtful_coefficient", "classes", DEBTS):
        hidden = not bad_debt_reserve_created(_get(doc, "organization"))
        if field == "doubtful_coefficient":
            hidden = hidden or method != "coefficient"
        elif field == "classes":
            hidden = hidden or method != "classification"
        elif field == DEBTS:
            hidden = hidden or method != "absolute"
    elif field in VACATION_GROUP:
        hidden = not _get(doc, "vacation_reserve")
    elif field in ("warranty_expense_item", "warranty_norms"):
        hidden = not _get(doc, "warranty_provision")
    return {"read_only": field == "organization" and not _is_new(doc), "hidden": hidden}


def _is_new(doc):
    if isinstance(doc, dict):
        return bool(doc.get("__islocal"))
    return bool(getattr(doc, "__islocal", False))


# ---------------------------------------------------------------- «При зміні»


@on_change(DOCTYPE, "vacation_reserve")
def on_change_vacation_reserve(doc, row=None):
    """`vacation_reserve` = ні hides and clears the rest of the group, after the confirmation of the user."""
    if _get(doc, "vacation_reserve"):
        return
    if not any(_get(doc, field) for field in VACATION_GROUP):
        return
    confirm("Резерв відпусток вимкнено: суми, ставка ЄСВ і стаття будуть очищені. Продовжити?", key="clear_vacation_group")
    for field in VACATION_GROUP:
        _set(doc, field, None)


@on_change(DOCTYPE, "warranty_provision")
def on_change_warranty_provision(doc, row=None):
    """`warranty_provision` = ні hides the table «Гарантійні норми»; the values stay (hiding never clears)."""
    return field_state(doc, "warranty_norms")


@on_change(DOCTYPE, "doubtful_method")
def on_change_method(doc, row=None):
    """The method switches the visibility of the classes, the coefficient and the table of doubtful debts."""
    return {field: field_state(doc, field) for field in ("classes", "doubtful_coefficient", DEBTS)}


def _counterparty_of(doctype, name):
    """Counterparty of a settlement document; None when the document has none."""
    if not doctype or not name or not frappe.db.exists("DocType", doctype):
        return None
    if not frappe.get_meta(doctype).has_field("counterparty"):
        return None
    return frappe.db.get_value(doctype, name, "counterparty")


@on_change(DOCTYPE, f"{DEBTS}.counterparty")
def on_change_debt_counterparty(doc, row=None):
    """The counterparty of a row clears the contract and the document of another counterparty."""
    if row is None:
        return
    counterparty = _get(row, "counterparty")
    contract = _get(row, "contract")
    if contract and frappe.db.get_value("Counterparty Contract", contract, "counterparty") != counterparty:
        _set(row, "contract", None)
    document = _get(row, "settlement_document")
    if document:
        owner = _counterparty_of(_get(row, "settlement_document_type"), document)
        if owner != counterparty:
            _set(row, "settlement_document", None)
            _set(row, "settlement_document_type", None)


# ---------------------------------------------------------------- «Заповнити простроченою заборгованістю»


def _d(value):
    return Decimal(str(value or 0))


def _contract_terms(contracts):
    """{contract: (settlement_mode, payment_term_days)}"""
    if not contracts:
        return {}
    rows = frappe.get_all(
        "Counterparty Contract",
        filters={"name": ["in", list(contracts)]},
        fields=["name", "settlement_mode", "payment_term_days"],
    )
    return {r.name: (r.settlement_mode or "by_contract", int(r.payment_term_days or 0)) for r in rows}


def overdue_debts(organization, date=None):
    """[{counterparty, contract, settlement_document_type, settlement_document, amount}] of the customer debts
    of the organization whose payment date is before `date` (today): by document for the contracts
    «За розрахунковими документами», the overdue part of the contract balance (FIFO) for the others."""
    date = getdate(date or nowdate())
    rows = frappe.get_all(
        CUSTOMER_REGISTER,
        filters={"organization": organization, "settlement_type": "debt", "posting_date": ["<=", date]},
        fields=[
            "counterparty",
            "contract",
            "settlement_document_type",
            "settlement_document",
            "registrar_type",
            "registrar",
            "posting_date",
            "amount",
        ],
        order_by="posting_date asc, posting_time asc, creation asc",
        limit_page_length=0,
    )
    if not rows:
        return []
    from beeone_app.counterparties.dossier_sections.settlements import _opening_due_dates

    terms = _contract_terms({r.contract for r in rows if r.contract})
    opening = _opening_due_dates({r.registrar for r in rows if r.registrar_type == OPENING})

    def due_of(row):
        if row.registrar_type == OPENING:
            found = opening.get((row.registrar, row.contract, row.settlement_document or None)) or opening.get(
                (row.registrar, row.contract, None)
            )
            if found:
                return getdate(found)
        return getdate(row.posting_date) + timedelta(days=terms.get(row.contract, ("by_contract", 0))[1])

    per_contract = defaultdict(list)
    for row in rows:
        per_contract[(row.counterparty, row.contract)].append(row)

    result = []
    for (counterparty, contract), items in per_contract.items():
        mode = terms.get(contract, ("by_contract", 0))[0]
        if mode == "by_documents":
            documents = {}
            for row in items:
                key = (row.settlement_document_type, row.settlement_document)
                entry = documents.setdefault(key, {"balance": ZERO, "due": None})
                entry["balance"] += _d(row.amount)
                if _d(row.amount) > 0:
                    due = due_of(row)
                    entry["due"] = due if entry["due"] is None else min(entry["due"], due)
            for (doc_type, document), entry in documents.items():
                if entry["balance"] > 0 and entry["due"] and entry["due"] < date:
                    result.append(_debt_row(counterparty, contract, doc_type, document, entry["balance"]))
            continue
        balance = sum((_d(r.amount) for r in items), ZERO)
        left, overdue = balance, ZERO
        # repayments cover the oldest receipts, so what is left is the newest receipts up to the balance
        for row in reversed(items):
            amount = _d(row.amount)
            if amount <= 0 or left <= 0:
                continue
            part = min(amount, left)
            left -= part
            if due_of(row) < date:
                overdue += part
        if overdue > 0:
            result.append(_debt_row(counterparty, contract, None, None, overdue))
    return result


def _debt_row(counterparty, contract, doc_type, document, amount):
    return {
        "counterparty": counterparty,
        "contract": contract,
        "settlement_document_type": doc_type or None,
        "settlement_document": document or None,
        "doubtful_amount": float(round(amount, 2)),
    }


def _document(doc):
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    if isinstance(doc, dict):
        doc = frappe.get_doc(doc)
    return doc


@frappe.whitelist()
def fill_overdue_debts(doc):
    """«Заповнити простроченою заборгованістю»: the table gets a row for every overdue customer debt."""
    doc = _document(doc)
    doc.set(DEBTS, [])
    if doc.organization:
        for row in overdue_debts(doc.organization):
            doc.append(DEBTS, row)
    return doc.as_dict()


# ---------------------------------------------------------------- «Обмеження вибору» (BUH-217)


@choice(DOCTYPE, "organization")
def choice_organization(doc, row=None):
    """Organizations with the ledger enabled; RLS narrows the list by the rights of the user.

    The check on save («Організація {о} не веде бухоблік») is in ProvisionSettings.validate."""
    from beeone_app.ledger.policy import organizations_with_ledger

    return {"name": ["in", organizations_with_ledger() or [""]]}


@choice(DOCTYPE, "reserve_release_item")
def choice_release_item(doc, row=None):
    return {"item_kind": "income", "deletion_mark": 0}


@choice(DOCTYPE, "warranty_expense_item")
def choice_warranty_item(doc, row=None):
    return {"item_kind": "expense", "deletion_mark": 0}


@choice(DOCTYPE, f"{DEBTS}.contract")
def choice_debt_contract(doc, row=None):
    counterparty = _get(row, "counterparty") if row is not None else None
    return {"counterparty": counterparty} if counterparty else {}


@frappe.whitelist()
def settlement_documents(doctype=None, txt=None, searchfield=None, start=0, page_len=20, filters=None):
    """Settlement documents with a customer debt of the counterparty (query of the field `settlement_document`)."""
    filters = frappe.parse_json(filters) if isinstance(filters, str) else (filters or {})
    rows = frappe.db.sql(
        """select settlement_document, settlement_document_type from `tabCustomer Settlements`
        where organization=%(organization)s and counterparty=%(counterparty)s and settlement_type='debt'
        and settlement_document_type=%(doctype)s and ifnull(settlement_document, '') != ''
        group by settlement_document, settlement_document_type having sum(amount) > 0
        order by settlement_document limit %(start)s, %(page_len)s""",
        {
            "organization": filters.get("organization"),
            "counterparty": filters.get("counterparty"),
            "doctype": filters.get("settlement_document_type"),
            "start": int(start),
            "page_len": int(page_len),
        },
    )
    return rows
