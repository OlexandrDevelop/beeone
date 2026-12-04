# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""А1/А5 «Покриття авансу» of the register «ПДВ: перша подія» for the sale documents (Sales Shipment, Service Act).

Source of truth: docs/пдв/регістр-перша-подія.md (А1) and docs/пдв/податкова-накладна.md (А5). The part of the sale offset
against the advances of the contract — the rows «Аванс» (expense) the document writes into «Розрахунки з покупцями» — is
covered by the payment: the receipt of the document is the uncovered part only (a tax invoice of the shipment is due on
the difference), and the not issued balance of the covering payment (event «Оплата») is written off by an expense. A
payment whose tax invoice is issued already has no balance: then nothing is written off, the shipment stays covered.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

MONEY = Decimal("0.01")


def _money(value: Decimal) -> float:
    return float(value.quantize(MONEY, rounding=ROUND_HALF_UP))


def covering_advances(settlement_rows) -> list[tuple]:
    """(document type, document, amount with VAT in the accounting currency) of the advances offset by the document."""
    return [
        (row["settlement_document_type"], row["settlement_document"], Decimal(str(-row["amount"])))
        for row in settlement_rows or []
        if row.get("settlement_type") == "advance" and row.get("direction") == "expense" and row.get("settlement_document")
    ]


def first_event_rows(doc, doctype, event_kind, per_rate, total, settlement_rows) -> list[dict]:
    """The rows of «ПДВ: перша подія» of a sale document.

    `per_rate` — {VAT rate: (base, VAT)} and `total` — the amount with VAT, both in the accounting currency.
    """
    advances = covering_advances(settlement_rows)
    covered = sum((amount for _type, _document, amount in advances), Decimal(0))
    share = min(covered / total, Decimal(1)) if total > 0 else Decimal(0)
    head = {
        "organization": doc.get("organization"),
        "direction": "issued",
        "counterparty": doc.get("counterparty"),
        "contract": doc.get("contract"),
    }
    rows = []
    for rate, (base, vat) in per_rate.items():
        base_left, vat_left = _money(base * (1 - share)), _money(vat * (1 - share))
        if base_left or vat_left:
            rows.append({
                **head, "event_document_type": doctype, "event_document": doc.name, "vat_rate": rate, "event_kind": event_kind,
                "base": base_left, "vat_amount": vat_left, "event_date": doc.get("posting_date"), "movement": "receipt",
            })
    rows.extend(_payment_write_offs(doc, head, advances))
    return rows


def _payment_write_offs(doc, head, advances) -> list[dict]:
    """А1: the not issued balance of a covering payment is decreased by the covered amount (an expense)."""
    rows = []
    for document_type, document, amount in advances:
        balances = frappe.db.sql(
            """select vat_rate, coalesce(sum(base), 0) as base, coalesce(sum(vat_amount), 0) as vat_amount
            from `tabVAT First Event`
            where organization = %(organization)s and direction = 'issued' and event_document_type = %(type)s
            and event_document = %(document)s and event_kind = 'payment' and registrar != %(registrar)s
            group by vat_rate""",
            {"organization": doc.get("organization"), "type": document_type, "document": document, "registrar": doc.name},
            as_dict=True,
        )
        left = amount
        for balance in balances:
            base, vat = Decimal(str(balance.base)), Decimal(str(balance.vat_amount))
            whole = base + vat
            if left <= 0 or whole <= 0:
                continue
            used = min(left, whole)
            left -= used
            rows.append({
                **head, "event_document_type": document_type, "event_document": document, "vat_rate": balance.vat_rate,
                "event_kind": "payment", "base": -_money(base * used / whole), "vat_amount": -_money(vat * used / whole),
                "event_date": doc.get("posting_date"), "movement": "expense",
            })
    return rows
