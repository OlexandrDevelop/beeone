# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Debt Offset: checks of posting — the amount of a row against the debt balance, the two sides against each other (VZR-03).

Source of truth: docs/взаєморозрахунки/взаємозалік.md («Перевірки при записі і проведенні», А1):
* the amount of a row ≤ the balance of the register by the key of the row — «Сума в рядку {n} перевищує залишок боргу ({залишок})»;
* `counter_claims`, `inter_organization`: Σ customers = Σ suppliers in the accounting currency (the difference of the rounding up to
  1 unit goes to the exchange difference) — «Суми заліку не збігаються: покупці {a}, постачальники {b}».
"""

from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.settlements.doctype.debt_offset.debt_offset_amounts import (
    ORDER_FIELDS,
    REGISTERS,
    balance_of,
    moment_of,
)
from beeone_app.settlements.doctype.debt_offset.debt_offset_registry import post_check

SUMMED_KINDS = ("counter_claims", "inter_organization")
ROUNDING_TOLERANCE = Decimal(1)


def fmt(value) -> str:
    """100.0 -> «100», 12.5 -> «12.5»."""
    text = f"{Decimal(str(flt(value))):.2f}"
    return text.rstrip("0").rstrip(".")


def check_row_balance(doc, register, key, amount, number):
    """The amount of the row does not exceed the balance of the register by the key."""
    balance = balance_of(register, key, moment_of(doc), exclude_doc=doc.get("name"))
    if flt(amount) > flt(balance) + 0.005:
        frappe.throw(_("Сума в рядку {0} перевищує залишок боргу ({1})").format(number, fmt(balance)))


def _debt_key(doc, row, register):
    key = {
        "organization": doc.get("organization"),
        "counterparty": side_party(doc, "supplier_debts" if register == REGISTERS["supplier"] else "customer_debts"),
        "contract": row.get("contract"),
        "settlement_type": row.get("settlement_type") or "debt",
        ORDER_FIELDS[register]: row.get(ORDER_FIELDS[register]),
    }
    if row.get("settlement_document"):
        key["settlement_document_type"] = row.get("settlement_document_type")
        key["settlement_document"] = row.get("settlement_document")
    return key


def side_party(doc, table):
    from beeone_app.settlements.doctype.debt_offset.debt_offset_debts_form import side_party as party

    return party(doc, table)


@post_check
def check_amounts_vs_balance(doc):
    from beeone_app.core.document import reflects_in_management

    if not reflects_in_management(doc):
        return  # the document writes no settlement movements: the balances of the settlement registers do not limit it
    kind = doc.get("operation_kind")
    if kind in SUMMED_KINDS:
        for table, register in (("customer_debts", REGISTERS["customer"]), ("supplier_debts", REGISTERS["supplier"])):
            for index, row in enumerate(doc.get(table) or [], start=1):
                if flt(row.get("settlement_amount")) > 0:
                    check_row_balance(doc, register, _debt_key(doc, row, register), row.get("settlement_amount"), row.get("idx") or index)
    elif kind == "debt_transfer":
        for index, row in enumerate(doc.get("debt_transfers") or [], start=1):
            if flt(row.get("settlement_amount")) <= 0 or not row.get("from_contract"):
                continue
            register = REGISTERS["supplier"] if row.get("ledger_kind") == "supplier" else REGISTERS["customer"]
            key = {
                "organization": doc.get("organization"),
                "counterparty": row.get("from_counterparty") or doc.get("counterparty"),
                "contract": row.get("from_contract"),
                "settlement_type": row.get("settlement_type") or "debt",
            }
            if row.get("from_document"):
                key["settlement_document_type"] = row.get("from_document_type")
                key["settlement_document"] = row.get("from_document")
            check_row_balance(doc, register, key, row.get("settlement_amount"), row.get("idx") or index)


@post_check
def check_sides_equal(doc):
    if doc.get("operation_kind") not in SUMMED_KINDS:
        return
    customers = sum((Decimal(str(flt(r.get("amount")))) for r in doc.get("customer_debts") or []), Decimal(0))
    suppliers = sum((Decimal(str(flt(r.get("amount")))) for r in doc.get("supplier_debts") or []), Decimal(0))
    if abs(customers - suppliers) > ROUNDING_TOLERANCE:
        frappe.throw(_("Суми заліку не збігаються: покупці {0}, постачальники {1}").format(fmt(customers), fmt(suppliers)))
