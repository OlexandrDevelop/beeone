# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Debt Offset: debt balances of the settlement registers and algorithm A1 (VZR-022).

Source of truth: docs/взаєморозрахунки/взаємозалік.md (section «Алгоритми › А1»).
`balance_of` and `recalc_amounts` are used by the row behaviour (debt_offset_debts_form.py) and by later tasks.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import flt, get_datetime, getdate

DOCTYPE = "Debt Offset"
DEBT_TABLES = ("customer_debts", "supplier_debts")
SUMMED_KINDS = ("counter_claims", "inter_organization")
REGISTERS = {
    "customer": "Customer Settlements",
    "supplier": "Supplier Settlements",
}
ORDER_FIELDS = {"Customer Settlements": "customer_order", "Supplier Settlements": "supplier_order"}
KEY_FIELDS = (
    "organization",
    "counterparty",
    "contract",
    "settlement_document_type",
    "settlement_document",
    "customer_order",
    "supplier_order",
    "settlement_type",
)


def _get(doc, key, default=None):
    if isinstance(doc, dict):
        value = doc.get(key, default)
    else:
        value = doc.get(key)
    return default if value is None else value


def _set(doc, key, value):
    if isinstance(doc, dict):
        doc[key] = value
    else:
        doc.set(key, value)


def _register_name(register):
    """`customer` / `supplier` or the DocType name of the register."""
    return REGISTERS.get(register, register)


def moment_of(doc):
    """The moment of the document: posting date and time."""
    date = str(_get(doc, "posting_date") or frappe.utils.today())[:10]
    time = str(_get(doc, "posting_time") or "23:59:59")
    return get_datetime(f"{date} {time}")


def balance_of(register, key, at_moment, exclude_doc=None):
    """Balance of `amount_currency` of the register by the key on the moment, without the movements of `exclude_doc`.

    `key` holds the dimensions (organization, counterparty, contract, settlement_document_type, settlement_document,
    customer_order / supplier_order, settlement_type); a missing or empty dimension is not filtered.
    `exclude_doc` is the document (or its name) whose own movements are left out — needed on re-posting.
    """
    table = _register_name(register)
    conditions, values = ["1 = 1"], {}
    for fieldname in KEY_FIELDS:
        value = (key or {}).get(fieldname)
        if value not in (None, ""):
            conditions.append(f"`{fieldname}` = %({fieldname})s")
            values[fieldname] = value
    moment = get_datetime(at_moment) if at_moment else None
    if moment:
        conditions.append("(`posting_date` < %(day)s or (`posting_date` = %(day)s and `posting_time` <= %(time)s))")
        values.update(day=moment.date(), time=moment.time().strftime("%H:%M:%S.%f"))
    if exclude_doc:
        own = exclude_doc if isinstance(exclude_doc, str) else _get(exclude_doc, "name")
        if own:
            conditions.append("(`registrar` IS NULL OR `registrar` != %(own)s OR `registrar_type` != %(own_type)s)")
            values.update(own=own, own_type=DOCTYPE)
    rows = frappe.db.sql(
        f"select coalesce(sum(`amount_currency`), 0) from `tab{table}` where {' and '.join(conditions)}", values
    )
    return flt(rows[0][0]) if rows else 0.0


def _round2(value):
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def a1_amount(settlement_amount, currency, day):
    """A1: round(settlement_amount × (rate / multiplicity) on the date, 2); the accounting currency stays as is."""
    from beeone_app.company import currency_rates
    from beeone_app.company.settings import get_setting

    if not currency or currency == get_setting("accounting_currency"):
        return _round2(flt(settlement_amount))
    found = currency_rates.require_rate(currency, day)
    value = Decimal(str(flt(settlement_amount))) * Decimal(str(found["rate"])) / Decimal(int(found["multiplicity"] or 1))
    return _round2(value)


def recalc_row(doc, row):
    """A1 for one row of customer_debts / supplier_debts on the date of the document."""
    contract = _get(row, "contract")
    currency = frappe.db.get_value("Counterparty Contract", contract, "settlement_currency") if contract else None
    day = getdate(str(_get(doc, "posting_date") or frappe.utils.today())[:10])
    _set(row, "amount", a1_amount(_get(row, "settlement_amount", 0), currency, day))


def recalc_document_amount(doc):
    """`document_amount`: Σ customer_debts.amount (counter_claims, inter_organization); Σ debt_transfers / advance_rows.settlement_amount."""
    kind = _get(doc, "operation_kind")
    if kind in SUMMED_KINDS:
        total = sum(Decimal(str(flt(_get(row, "amount", 0)))) for row in _get(doc, "customer_debts", []) or [])
    elif kind == "debt_transfer":
        total = sum(Decimal(str(flt(_get(row, "settlement_amount", 0)))) for row in _get(doc, "debt_transfers", []) or [])
    elif kind == "advance_offset":
        total = sum(Decimal(str(flt(_get(row, "settlement_amount", 0)))) for row in _get(doc, "advance_rows", []) or [])
    else:
        return
    _set(doc, "document_amount", float(total))


def recalc_amounts(doc):
    """A1 for all rows of all debt tables, then `document_amount`."""
    for table in DEBT_TABLES:
        for row in _get(doc, table, []) or []:
            recalc_row(doc, row)
    recalc_document_amount(doc)
