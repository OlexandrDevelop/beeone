# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Rent Accrual: defaults, field reactions, the A1 monthly amount and the «Заповнити» command (MAI-028, MAI-029).

Source of truth: docs/майно/нарахування-оренди.md (Поведінка полів; Підсумки документа; А1).
"""

import frappe
from frappe.utils import add_months, flt, get_last_day, getdate, nowdate

from beeone_app.assets import lease_state
from beeone_app.core import forms
from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create, totals

DOCTYPE = "Rent Accrual"
ROWS = "leases"
MAIN_BUSINESS_LINE = "main_activity"
POSTING_TIME = "23:59:00"
CLEAR_QUESTION = "Рядки буде очищено. Продовжити?"


def _get(doc, field, default=None):
    value = doc.get(field, default) if hasattr(doc, "get") else getattr(doc, field, default)
    return default if value is None else value


def _set(doc, field, value):
    if isinstance(doc, dict):
        doc[field] = value
    else:
        doc.set(field, value)


def _rows(doc):
    return _get(doc, ROWS, []) or []


def _main_business_line():
    if not frappe.db.table_exists("Business Line"):
        return None
    return frappe.db.get_value("Business Line", {"predefined_id": MAIN_BUSINESS_LINE})


def _main_organization():
    from beeone_app.company.doctype.bank_account.bank_account_form import main_organization

    return main_organization()


def month_end(day):
    return get_last_day(getdate(day))


# ---------------------------------------------------------------- A1


def vat_percent(lease) -> float:
    rate = frappe.db.get_value("Lease Agreement", lease, "vat_rate")
    return flt(frappe.db.get_value("VAT Rate", rate, "rate")) if rate else 0.0


def is_vat_payer(doc) -> bool:
    from beeone_app.company.policy import is_vat_payer as payer

    return payer(_get(doc, "organization"), _get(doc, "posting_date") or nowdate())


def split_vat(doc, row):
    """A1 step 3: `amount_net` and `vat_amount` of the amount with VAT."""
    amount = flt(_get(row, "amount"), 2)
    percent = vat_percent(_get(row, "lease")) if _get(row, "lease") else 0.0
    if percent > 0 and is_vat_payer(doc):
        net = round(amount / (1 + percent / 100), 2)
    else:
        net = amount
    _set(row, "amount_net", net)
    _set(row, "vat_amount", round(amount - net, 2))


def calc_row(doc, row):
    """`lease` -> lessor, A1 steps 1-3."""
    lease = _get(row, "lease")
    day = _get(doc, "posting_date")
    if not lease or not day:
        for field in ("counterparty", "days", "amount", "amount_net", "vat_amount"):
            _set(row, field, None if field == "counterparty" else 0)
        return
    values = frappe.db.get_value(
        "Lease Agreement", lease, ["counterparty", "monthly_rent", "end_date"], as_dict=True
    )
    days = lease_state.rented_days(lease, day, values.end_date)
    _set(row, "counterparty", values.counterparty)
    _set(row, "days", days)
    _set(row, "amount", round(flt(values.monthly_rent) * days / getdate(month_end(day)).day, 2))
    split_vat(doc, row)


def calc_total(doc):
    _set(doc, "total_net", round(sum(flt(_get(r, "amount_net")) for r in _rows(doc)), 2))
    _set(doc, "total_vat", round(sum(flt(_get(r, "vat_amount")) for r in _rows(doc)), 2))


def recalc_rows(doc):
    """The date changed: every row is calculated again by A1."""
    for row in _rows(doc):
        calc_row(doc, row)
    calc_total(doc)


@totals(DOCTYPE)
def totals_accrual(doc):
    calc_total(doc)


# ---------------------------------------------------------------- defaults


@on_create(DOCTYPE)
def on_create_accrual(doc):
    _set(doc, "posting_date", month_end(nowdate()))
    _set(doc, "posting_time", POSTING_TIME)
    _set(doc, "organization", _main_organization())
    _set(doc, "business_line", _main_business_line())


@on_copy(DOCTYPE)
def on_copy_accrual(doc, source):
    """The last day of the month after the date of the original."""
    original = _get(source, "posting_date") or _get(doc, "posting_date") or nowdate()
    _set(doc, "posting_date", month_end(add_months(getdate(original), 1)))
    _set(doc, "posting_time", POSTING_TIME)
    recalc_rows(doc)


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    """The date snaps to the last day of its month; the rows are recalculated."""
    if _get(doc, "posting_date"):
        _set(doc, "posting_date", month_end(_get(doc, "posting_date")))
        _set(doc, "posting_time", POSTING_TIME)
    recalc_rows(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    if _rows(doc):
        confirm(CLEAR_QUESTION)
        _set(doc, ROWS, [])
    calc_total(doc)


@on_change(DOCTYPE, "leases.lease")
def on_change_lease(doc, row=None):
    if row is None:
        return
    calc_row(doc, row)
    calc_total(doc)


@on_change(DOCTYPE, "leases.amount")
def on_change_amount(doc, row=None):
    """A hand-corrected amount (by the lessor's act): `amount_net` and `vat_amount` follow it."""
    if row is None:
        return
    split_vat(doc, row)
    calc_total(doc)


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "leases.lease", message="Договір «{значення}» не підходить до документа")
def choose_lease(doc, row=None):
    """Operating-lease contracts of the organization (the server check in the controller gives the row message)."""
    filters = {"lease_kind": lease_state.OPERATING, "deletion_mark": 0}
    if _get(doc, "organization"):
        filters["organization"] = _get(doc, "organization")
    return filters


# ---------------------------------------------------------------- command «Заповнити»


def fill_leases(doc, confirmed=None):
    """Command «Заповнити»: the rows are rebuilt from the leases that need an accrual for the month."""
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    if not isinstance(doc, frappe.model.document.Document):
        doc = frappe.get_doc(doc)
    if isinstance(confirmed, str):
        confirmed = frappe.parse_json(confirmed)
    previous = forms._CONFIRMED_CONTEXT
    forms._CONFIRMED_CONTEXT = confirmed or []
    try:
        if doc.get(ROWS):
            forms.confirm("Таблицю буде перезаповнено. Продовжити?", key="refill_leases")
    finally:
        forms._CONFIRMED_CONTEXT = previous
    doc.set(ROWS, [])
    day = getdate(_get(doc, "posting_date") or nowdate())
    for lease in lease_state.leases_to_accrue(_get(doc, "organization"), day, _get(doc, "name")):
        doc.append(ROWS, {"lease": lease})
    for number, row in enumerate(doc.get(ROWS), 1):
        row.idx = number
        calc_row(doc, row)
    calc_total(doc)
    return doc


fill_leases = frappe.whitelist()(fill_leases)
