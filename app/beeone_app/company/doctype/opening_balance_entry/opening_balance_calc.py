# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Opening Balance Entry: shared algorithms А1–А5 (KOM-191, KOM-194).

Source: docs/компанія/введення-початкових-залишків.md (Підсумки документа, Алгоритми А2–А5).
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import flt

# operation kind -> (table, column summed into document_amount, take the modulus)
TOTAL_COLUMNS = {
    "inventory": ("inventory", "amount", False),
    "cash": ("cash", "amount_accounting", False),
    "customer_settlements": ("customer_settlements", "amount", True),
    "supplier_settlements": ("supplier_settlements", "amount", True),
    "advance_holders": ("advance_holders", "amount", True),
    "payroll_settlements": ("payroll_settlements", "amount", True),
    "commission_out": ("commission_stock", "amount", False),
    "commission_in": ("commission_stock", "amount", False),
    "fixed_assets": ("fixed_assets", "initial_cost", False),
}

# table -> (currency amount column, accounting amount column)
CURRENCY_TABLES = {
    "cash": ("amount", "amount_accounting"),
    "customer_settlements": ("amount_currency", "amount"),
    "supplier_settlements": ("amount_currency", "amount"),
    "advance_holders": ("amount_currency", "amount"),
}

# operation kind -> contract kind of the main contract
CONTRACT_KINDS = {
    "customer": "with_customer",
    "supplier": "with_supplier",
    "commission_out": "with_commission_agent",
    "commission_in": "with_consignor",
}


def accounting_amount(amount_currency, rate, multiplicity) -> float:
    """А2: round(amount_currency × rate / multiplicity, 2)."""
    return round(flt(amount_currency) * flt(rate) / (flt(multiplicity) or 1), 2)


def _accounting_currency():
    from beeone_app.company.settings import get_setting

    return get_setting("accounting_currency")


def rate_on(currency, date):
    """А3: (rate, multiplicity) of the latest Currency Rate on or before the date; None if there is none."""
    if not currency or currency == _accounting_currency():
        return 1, 1
    found = frappe.db.get_value(
        "Currency Rate",
        {"currency": currency, "rate_date": ["<=", str(date)[:10]]},
        ["rate", "multiplicity"],
        order_by="rate_date desc, creation desc",
    )
    if not found:
        return None
    return float(found[0]), int(found[1] or 1)


def main_contract(counterparty, organization, kind):
    """А5: the oldest contract of the counterparty and organization of the kind in the accounting currency."""
    # with use_contracts off the single main contract is the one in the accounting currency too
    contract_kind = CONTRACT_KINDS.get(kind, kind)
    filters = {
        "counterparty": counterparty,
        "organization": organization,
        "contract_kind": contract_kind,
        "settlement_currency": _accounting_currency(),
    }
    return frappe.db.get_value("Counterparty Contract", filters, "name", order_by="creation asc, name asc")


def _round2(value) -> float:
    """Half-up rounding to 0.01 (3 × 0.335 = 1.005 -> 1.01)."""
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _get(row, key):
    return row.get(key) if isinstance(row, dict) else getattr(row, key, None)


def _set(row, key, value):
    if isinstance(row, dict):
        row[key] = value
    else:
        setattr(row, key, value)


def recalc_inventory_row(row, changed):
    """А1: recalculate a row of «Запаси» (and «Запаси на комісії») after a change of qty, price, amount or uom."""
    qty = Decimal(str(flt(_get(row, "qty"))))
    if changed in ("qty", "price"):
        _set(row, "amount", _round2(qty * Decimal(str(flt(_get(row, "price"))))))
    elif changed in ("amount", "uom"):
        if qty:
            _set(row, "price", _round2(Decimal(str(flt(_get(row, "amount")))) / qty))
    return row


def recalc_document_amount(doc):
    """А4: document_amount from the table of the operation kind."""
    spec = TOTAL_COLUMNS.get(doc.get("operation_kind"))
    total = 0.0
    if spec:
        table, column, modulus = spec
        for row in doc.get(table) or []:
            value = flt(row.get(column))
            total += abs(value) if modulus else value
    doc.document_amount = round(total, 2)
    return doc.document_amount


def reread_rates(doc):
    """А3 + А2 for the rows with a foreign currency on the document date; a missing rate is reported."""
    date = str(doc.get("posting_date") or frappe.utils.today())[:10]
    accounting = _accounting_currency()
    for table, (source, target) in CURRENCY_TABLES.items():
        for row in doc.get(table) or []:
            currency = row.get("currency")
            if not currency or currency == accounting:
                continue
            found = rate_on(currency, date)
            if not found:
                row.exchange_rate = None
                row.exchange_multiplicity = None
                frappe.msgprint(
                    frappe._("Не встановлено курс валюти «{0}» на {1}").format(currency, _format_date(date)),
                    indicator="orange",
                )
                continue
            row.exchange_rate, row.exchange_multiplicity = found
            setattr(row, target, accounting_amount(row.get(source), found[0], found[1]))


def _format_date(date) -> str:
    return frappe.utils.getdate(date).strftime("%d.%m.%Y")
