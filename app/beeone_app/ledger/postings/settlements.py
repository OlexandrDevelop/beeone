# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""A4 «Борг і аванс» (docs/бухоблік/проводки-документів.md): entries from the movements of the settlement registers.

Every movement of «Customer Settlements» / «Supplier Settlements» gives one entry on the settlements account
(``РО(розрахунки, договір)``, type «Борг») or on the advances account (``РО(аванси, договір)``, type «Аванс»). The split of a
payment between the debt and the advance is already in the movements: the ledger does not calculate it a second time.
The rule of the document chooses the side (``side_map``); the other side of the entry is filled by the rule.
"""

import frappe
from frappe.beeone.registers.record_set import RecordSet

from beeone_app.ledger.postings.subconto import build
from beeone_app.ledger.resolver import account_for

REGISTERS = ("Customer Settlements", "Supplier Settlements")
DEBT, ADVANCE = "debt", "advance"
_TYPES = {"debt": DEBT, "борг": DEBT, "advance": ADVANCE, "аванс": ADVANCE}
_SIDES = ("dr", "cr")
OTHER_KIND = "other"


def _get(row, name):
    if isinstance(row, dict):
        return row.get(name)
    return getattr(row, name, None)


def _settlement_type(row) -> str:
    value = str(_get(row, "settlement_type") or "").strip().lower()
    if value not in _TYPES:
        raise ValueError(f"Unknown settlement type {_get(row, 'settlement_type')!r}")
    return _TYPES[value]


def _side(side_map: dict, kind: str) -> str:
    side = (side_map or {}).get(kind)
    if side not in _SIDES:
        raise ValueError(f"side_map has no side «dr» / «cr» for {kind!r}")
    return side


def _accounting_currency():
    from beeone_app.company.settings import get_setting

    return get_setting("accounting_currency")


def _contract_values(contract) -> dict:
    return frappe.db.get_value("Counterparty Contract", contract, ["contract_kind", "settlement_currency"], as_dict=True) or {}


def _account(doc, register: str, kind: str, contract: str, foreign: bool, contract_kind) -> str:
    if contract_kind == OTHER_KIND:
        # no own account for «Інше»: the side of the register picks 377 (receivable) or 685 (payable)
        sign = "debit" if register == "Customer Settlements" else "credit"
        return account_for("settlements", doc.organization, contract=contract, currency=foreign, sign=sign).account
    purpose = "settlements" if kind == DEBT else "advances"
    return account_for(purpose, doc.organization, contract=contract, currency=foreign).account


def entries_from_movements(doc, register: str, side_map: dict, movements=None) -> list[dict]:
    """Entries of A4 for the movements of ``register`` written by ``doc``.

    ``side_map`` maps «debt» / «advance» to the side of the settlements / advances account: ``{"debt": "cr", "advance": "cr"}``.
    Each entry has only that side (``dr`` or ``cr``, its subconto, currency and currency amount) and ``amount``; the rule adds
    the opposite side. ``movements`` replaces the read of the register set (for rules that already hold the rows).
    """
    if register not in REGISTERS:
        raise ValueError(f"Not a settlement register: {register}")
    if movements is None:
        movements = RecordSet(register, doc.doctype, doc.name).read()
    base = _accounting_currency()

    entries = []
    for row in movements:
        amount = _get(row, "amount") or 0
        if not amount:
            continue
        kind = _settlement_type(row)
        side = _side(side_map, kind)
        contract = _get(row, "contract")
        values = _contract_values(contract)
        currency = values.get("settlement_currency")
        foreign = bool(currency and currency != base)
        account = _account(doc, register, kind, contract, foreign, values.get("contract_kind"))

        subconto = build(
            account,
            counterparty=_get(row, "counterparty"),
            contract=contract,
            settlement_document=_pair(row),
        )
        entry = {side: account, f"{side}_subconto": subconto, "amount": amount}
        if foreign:
            entry[f"currency_{side}"] = currency
            entry[f"currency_amount_{side}"] = _get(row, "amount_currency") or 0
        entries.append(entry)
    return entries


def _pair(row):
    """The settlement document of the movement as (DocType, name); empty when the movement has none."""
    name = _get(row, "settlement_document")
    doctype = _get(row, "settlement_document_type")
    return (doctype, name) if doctype and name else None
