# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Posting rules of the finance lease: ФЛ-1, ФЛ-2, ФЛ-3 (BUH-223).

Source of truth: docs/бухоблік/проводки-документів.md («майно»), docs/майно/отримання-в-оренду.md,
docs/майно/нарахування-за-фінансовою-орендою.md.

- ФЛ-1: Leased Asset Receipt / finance: Дт 152 (НА = `asset` of the lease) Кт 531 (К = lessor; Д = contract) on `amount`.
- ФЛ-2: `vat_amount` > 0: Дт 644 (К; ДР = this document), for a non-payer Дт 152 (НА), Кт 685 (К; Д) on `vat_amount`.
- ФЛ-3: Lease Interest Accrual: Дт 952 (СДВ = `income_expense_item`) Кт 531 (К; Д) on `amount`.
"""

import frappe

from hivefirm.ledger.postings import PostingContext, rule
from hivefirm.ledger.postings import common as c
from hivefirm.ledger.postings.subconto import build

RECEIPT = "Leased Asset Receipt"
ACCRUAL = "Lease Interest Accrual"
FINANCE = "finance"


def _lease(doc) -> dict:
    return frappe.db.get_value("Lease Agreement", doc.get("lease"), ["counterparty", "contract", "asset"], as_dict=True) or {}


def _lessor_subconto(account: str, lease: dict) -> dict:
    return build(account, counterparty=lease.get("counterparty"), contract=lease.get("contract"))


@rule("ФЛ-1", RECEIPT, operation=FINANCE)
def rule_fl_1(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    amount = c.d(doc.get("amount"))
    if amount <= 0:
        return []
    lease = _lease(doc)
    return [
        {
            "dr": "152",
            "dr_subconto": build("152", fixed_asset=lease.get("asset")),
            "cr": "531",
            "cr_subconto": _lessor_subconto("531", lease),
            "amount": c.base(doc, amount),
            "content": "Отримано об'єкт фінансової оренди",
        }
    ]


@rule("ФЛ-2", RECEIPT, operation=FINANCE, when=lambda ctx: c.d(ctx.doc.get("vat_amount")) > 0)
def rule_fl_2(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    vat = c.d(doc.get("vat_amount"))
    if vat <= 0:
        return []
    lease = _lease(doc)
    if c.payer(doc):
        dr = c.VAT_CREDIT
        dr_subconto = build(dr, counterparty=lease.get("counterparty"), settlement_document=(doc.doctype, doc.name))
    else:
        dr = "152"
        dr_subconto = build(dr, fixed_asset=lease.get("asset"))
    return [
        {
            "dr": dr,
            "dr_subconto": dr_subconto,
            "cr": "685",
            "cr_subconto": _lessor_subconto("685", lease),
            "amount": c.base(doc, vat),
            "content": "ПДВ лізингодавця на вартість договору",
        }
    ]


@rule("ФЛ-3", ACCRUAL)
def rule_fl_3(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    amount = c.d(doc.get("amount"))
    if amount <= 0:
        return []
    lease = _lease(doc)
    return [
        {
            "dr": "952",
            "dr_subconto": build("952", income_expense_item=doc.get("income_expense_item")),
            "cr": "531",
            "cr_subconto": _lessor_subconto("531", lease),
            "amount": c.base(doc, amount),
            "content": "Відсотки за фінансовою орендою",
        }
    ]
