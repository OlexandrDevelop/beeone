# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Loan: behavior of the header fields — defaults, copy, lender, contract, kind, term, dates (GRO-331); FND-004.

Source of truth: docs/гроші/кредити-і-позики.md, "Поведінка полів › Шапка" and "Алгоритми › А1".
Server checks and prohibitions are in loan.py (GRO-332); the choice limits are here.
"""

import frappe
from frappe.utils import date_diff, getdate

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create
from beeone_app.money.doctype.loan.loan import LOCKED_AFTER_POSTING, ledger_account_for

DOCTYPE = "Loan"
OTHER_KIND = "other"
LONG_TERM_DAYS = 365  # a term over 12 months is long-term
TERM_HINT = "Строк кредиту понад 12 місяців: рекомендується «Довгостроковий»"


def _get(doc, field, default=None):
    value = doc.get(field) if hasattr(doc, "get") else getattr(doc, field, None)
    return default if value is None else value


def _single_other_contract(lender):
    """The only «Інше» contract of the lender; none or several give None."""
    if not lender:
        return None
    found = frappe.get_all(
        "Counterparty Contract",
        filters={"counterparty": lender, "contract_kind": OTHER_KIND, "deletion_mark": 0},
        pluck="name",
        limit=2,
    )
    return found[0] if len(found) == 1 else None


def _recalculate_account(doc):
    account = ledger_account_for(_get(doc, "loan_kind"), _get(doc, "term_kind"), _get(doc, "currency"))
    doc.ledger_account = account if account and frappe.db.exists("Ledger Account", account) else None


def term_hint(doc):
    """The hint «Довгостроковий» when the dates span more than 12 months and the term is short; else None."""
    start, end = _get(doc, "start_date"), _get(doc, "end_date")
    if not start or not end or _get(doc, "term_kind") == "long_term":
        return None
    if date_diff(getdate(end), getdate(start)) > LONG_TERM_DAYS:
        return TERM_HINT
    return None


@on_create(DOCTYPE)
def on_create_loan(doc):
    doc.loan_kind = "bank_credit"
    doc.term_kind = "short_term"
    doc.principal = 0
    doc.annual_rate = 0
    doc.contract = _single_other_contract(_get(doc, "lender"))
    _fill_from_contract(doc)


@on_copy(DOCTYPE)
def on_copy_loan(doc, source):
    """The rest stays as in the original; the code is given anew at the first save."""
    doc.code = None
    doc.loan_title = None
    doc.contract = None


def _fill_from_contract(doc):
    contract = _get(doc, "contract")
    if not contract:
        return
    values = frappe.db.get_value(
        "Counterparty Contract", contract, ["organization", "settlement_currency", "contract_date"], as_dict=True
    )
    if values:
        doc.organization = values.organization
        doc.currency = values.settlement_currency
        # The start is the date of the contract; the end stays empty.
        doc.start_date = values.contract_date
    _recalculate_account(doc)


@on_change(DOCTYPE, "lender")
def on_change_lender(doc, row=None):
    contract = _get(doc, "contract")
    if contract and frappe.db.get_value("Counterparty Contract", contract, "counterparty") != _get(doc, "lender"):
        doc.contract = None


@on_change(DOCTYPE, "contract")
def on_change_contract(doc, row=None):
    _fill_from_contract(doc)


def _on_change_dates(doc, row=None):
    """A hint only: the value of term_kind is not changed."""
    hint = term_hint(doc)
    if hint:
        frappe.msgprint(hint, indicator="blue", alert=True)


on_change(DOCTYPE, "start_date")(_on_change_dates)
on_change(DOCTYPE, "end_date")(_on_change_dates)


@on_change(DOCTYPE, "loan_kind")
def on_change_loan_kind(doc, row=None):
    _recalculate_account(doc)


@on_change(DOCTYPE, "term_kind")
def on_change_term_kind(doc, row=None):
    _recalculate_account(doc)


@choice(DOCTYPE, "lender")
def lender_choice(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "contract", message="Договір „{значення}“ не належить кредитору")
def contract_choice(doc, row=None):
    return {"counterparty": _get(doc, "lender") or ""}


def read_only_fields(doc):
    """`code`, `organization`, `currency` and `ledger_account` always; the terms once documents are posted."""
    fields = ["code", "organization", "currency", "ledger_account"]
    from beeone_app.money.doctype.loan.loan import has_posted_documents

    if _get(doc, "name") and not doc.get("__islocal") and has_posted_documents(doc.name):
        fields += list(LOCKED_AFTER_POSTING)
    return fields
