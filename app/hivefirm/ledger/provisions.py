# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Provision calculations: A1 «Сумнівні борги» of the document «Нарахування резервів» (BUH-219).

Source of truth: docs/бухоблік/нарахування-резервів.md (Алгоритми › А1; Підсумки документа).
The base is the debit balance of 361, 362 by the subconto «Документ розрахунків» on the date; advances (credit balances)
are not reserved. The result is plain dict rows of the table «Рядки розрахунку».
"""

from collections import defaultdict
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import getdate

RECEIVABLE_ACCOUNTS = ("361", "362")
RESERVE_ACCOUNT = "38"
LEDGER_ENTRY = "Ledger Entry"
SETTINGS = "Provision Settings"
SLOTS = (1, 2, 3)
ZERO = Decimal("0")


def money(value):
    """Decimal rounded to kopecks, half up."""
    return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _d(value):
    return Decimal(str(value or 0))


def _get(row, key, default=None):
    value = row.get(key, default) if hasattr(row, "get") else getattr(row, key, default)
    return default if value is None else value


def calc_amount(base, percent):
    """amount = round(base × percent / 100, 2), half up."""
    return float(money(_d(base) * _d(percent) / 100))


def settings_of(organization):
    """Provision Settings of the organization as a document; None when it does not exist."""
    if not organization or not frappe.db.exists(SETTINGS, organization):
        return None
    return frappe.get_doc(SETTINGS, organization)


# ---------------------------------------------------------------- the base: debit balance of 361, 362 by documents


def receivable_balances(organization, date):
    """{(counterparty, contract, document_type, document): balance} of the debit balances on the end of `date`.

    Credit balances (advances) and zero balances are left out.
    """
    type_fields = {
        "debit": [f"subconto_dr_doctype_{i}" for i in SLOTS],
        "credit": [f"subconto_cr_doctype_{i}" for i in SLOTS],
    }
    totals = defaultdict(lambda: ZERO)
    for row in _balances_with_types(organization, date, type_fields):
        counterparty, contract, document = row["subs"]
        doc_type = row["types"][2]
        key = (counterparty or None, contract or None, (doc_type or None) if document else None, document or None)
        totals[key] += _d(row["amount"])
    return {key: value for key, value in totals.items() if value > 0}


def _balances_with_types(organization, date, type_fields):
    from frappe.beeone import accounting_query as aq

    from hivefirm.ledger.queries import REGISTER

    return aq.acc_entry_balances(REGISTER, organization, getdate(date), list(RECEIVABLE_ACCOUNTS), type_fields)


def _document_dates(balances):
    """{(document_type, document): posting_date} of the settlement documents of the balances."""
    by_type = defaultdict(set)
    for _counterparty, _contract, doc_type, document in balances:
        if doc_type and document:
            by_type[doc_type].add(document)
    dates = {}
    for doc_type, names in by_type.items():
        if not frappe.db.exists("DocType", doc_type) or not frappe.get_meta(doc_type).has_field("posting_date"):
            continue
        for found in frappe.get_all(
            doc_type, filters={"name": ["in", list(names)]}, fields=["name", "posting_date"], limit_page_length=0
        ):
            dates[(doc_type, found.name)] = getdate(found.posting_date)
    return dates


def _payment_terms(contracts):
    contracts = {c for c in contracts if c}
    if not contracts:
        return {}
    rows = frappe.get_all(
        "Counterparty Contract", filters={"name": ["in", list(contracts)]}, fields=["name", "payment_term_days"]
    )
    return {r.name: int(r.payment_term_days or 0) for r in rows}


def overdue_days(date, document_date, term_days):
    """date − (document date + payment term), not less than 0; 0 when the document has no date."""
    if not document_date:
        return 0
    return max((getdate(date) - (getdate(document_date) + timedelta(days=int(term_days or 0)))).days, 0)


def class_percent(classes, days):
    """Percent of the class the overdue days fall in; 0 when no class fits."""
    for item in sorted(classes, key=lambda c: int(_get(c, "days_from", 0) or 0)):
        low, high = int(_get(item, "days_from", 0) or 0), _get(item, "days_to")
        if days >= low and (high in (None, "") or days <= int(high)):
            return float(_get(item, "percent", 0) or 0)
    return 0.0


# ---------------------------------------------------------------- A1


def doubtful_rows(organization, date):
    """Rows of the table «Рядки розрахунку» for the doubtful debts of the organization on `date`, by the method of the settings."""
    settings = settings_of(organization)
    if not settings:
        return []
    date = getdate(date)
    balances = receivable_balances(organization, date)
    dates = _document_dates(balances)
    terms = _payment_terms(key[1] for key in balances)

    def days_of(key):
        return overdue_days(date, dates.get((key[2], key[3])), terms.get(key[1], 0))

    def row_of(key, base, days, percent, amount):
        counterparty, contract, doc_type, document = key
        return {
            "counterparty": counterparty,
            "contract": contract,
            "settlement_document_type": doc_type,
            "settlement_document": document,
            "base_amount": float(base),
            "overdue_days": days,
            "percent": percent,
            "amount": amount,
        }

    method = settings.doubtful_method or "classification"
    rows = []
    if method == "absolute":
        used = set()
        for debt in settings.get("doubtful_debts") or []:
            keys = [
                key
                for key in balances
                if key not in used
                and key[0] == debt.counterparty
                and (not debt.contract or key[1] == debt.contract)
                and (not debt.settlement_document or (key[2], key[3]) == (debt.settlement_document_type, debt.settlement_document))
            ]
            # the amount of a setting row is spread over the debts it matches, oldest key first, up to each base
            left = money(debt.doubtful_amount)
            for key in sorted(keys, key=lambda k: tuple(x or "" for x in k)):
                if left <= 0:
                    break
                base = balances[key]
                amount = min(left, base)
                left -= amount
                used.add(key)
                rows.append(row_of(key, base, days_of(key), float(round(amount / base * 100, 4)), float(amount)))
        return rows
    for key in sorted(balances, key=lambda k: tuple(x or "" for x in k)):
        base = balances[key]
        days = days_of(key)
        if method == "coefficient":
            percent = float(settings.doubtful_coefficient or 0)
        else:
            percent = class_percent(settings.get("classes") or [], days)
        rows.append(row_of(key, base, days, percent, calc_amount(base, percent)))
    return rows


# ---------------------------------------------------------------- the reserve 38


def reserve_balances(organization, date, exclude=None):
    """{counterparty: credit balance of 38} on the end of `date` without the entries of the document `exclude` = (doctype, name)."""
    from hivefirm.ledger.queries import entry_balances

    result = defaultdict(lambda: ZERO)
    for row in entry_balances(organization, [RESERVE_ACCOUNT], getdate(date)):
        result[row["subs"][0] or None] += -_d(row["amount"])
    if exclude and exclude[1]:
        for entry in frappe.get_all(
            LEDGER_ENTRY,
            filters={
                "registrar_type": exclude[0],
                "registrar": exclude[1],
                "organization": organization,
                "posting_date": ["<=", getdate(date)],
            },
            fields=["account_dr", "subconto_dr_1", "account_cr", "subconto_cr_1", "amount"],
            limit_page_length=0,
        ):
            if entry.account_cr == RESERVE_ACCOUNT:
                result[entry.subconto_cr_1 or None] -= _d(entry.amount)
            if entry.account_dr == RESERVE_ACCOUNT:
                result[entry.subconto_dr_1 or None] += _d(entry.amount)
    return dict(result)


def current_balance(organization, date, exclude=None):
    """Credit balance of 38 on the date without the document."""
    return float(money(sum(reserve_balances(organization, date, exclude).values(), ZERO)))


def delta_by_counterparty(organization, date, rows, exclude=None):
    """{counterparty: Σ amount_к − balance of 38 of к}; the counterparties with a reserve and no row are included."""
    result = defaultdict(lambda: ZERO)
    for row in rows:
        result[_get(row, "counterparty")] += money(_get(row, "amount", 0))
    for counterparty, balance in reserve_balances(organization, date, exclude).items():
        result[counterparty] -= balance
    return {key: float(money(value)) for key, value in result.items() if value}
