# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules of the finance lease: ФЛ-1, ФЛ-2, ФЛ-3 (BUH-223) and of the operating lease: ОР-1…ОР-4 (BUH-222).

Source of truth: docs/бухоблік/проводки-документів.md («майно»), docs/майно/отримання-в-оренду.md,
docs/майно/нарахування-за-фінансовою-орендою.md.

- ФЛ-1: Leased Asset Receipt / finance: Дт 152 (НА = `asset` of the lease) Кт 531 (К = lessor; Д = contract) on `amount`.
- ФЛ-2: `vat_amount` > 0: Дт 644 (К; ДР = this document), for a non-payer Дт 152 (НА), Кт 685 (К; Д) on `vat_amount`.
- ФЛ-3: Lease Interest Accrual: Дт 952 (СДВ = `income_expense_item`) Кт 684 (К; Д) on `amount` (T-2824: the interest is a
  liability to the lessor apart from the lease obligation 531, accrued monthly).
- ОР-1: Leased Asset Receipt / operating: one-sided Дт 01 (К = lessor) on `amount`.
- ОР-2: Leased Asset Return: one-sided Кт 01 (К = lessor) on `amount`.
- ОР-3: Rent Accrual, per row of «Договори»: Дт expense of `income_expense_item` of the lease (СДВ; П = `department` of the lease)
  Кт РО(розрахунки, Д) (К; Д; ДР = this document) on `amount_net` (a non-payer: `amount`).
- ОР-4: Rent Accrual, payer and `vat_amount` ≠ 0: Дт 644 (К; ДР = this document) Кт РО(розрахунки, Д) on `vat_amount`.
"""

import frappe

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.subconto import build
from beeone_app.ledger.resolver import account_for

RECEIPT = "Leased Asset Receipt"
ACCRUAL = "Lease Interest Accrual"
RETURN = "Leased Asset Return"
RENT = "Rent Accrual"
FINANCE = "finance"
OPERATING = "operating"
OFF_BALANCE = "01"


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
            "cr": "684",
            "cr_subconto": _lessor_subconto("684", lease),
            "amount": c.base(doc, amount),
            "content": "Відсотки за фінансовою орендою",
        }
    ]


@rule("ОР-1", RECEIPT, operation=OPERATING)
def rule_or_1(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    amount = c.d(doc.get("amount"))
    if amount <= 0:
        return []
    return [
        {
            "dr": OFF_BALANCE,
            # 01 has only «Контрагенти» in the chart: the lessor, without the contract
            "dr_subconto": build(OFF_BALANCE, counterparty=_lease(doc).get("counterparty")),
            "amount": c.base(doc, amount),
            "content": "Отримано майно в операційну оренду",
        }
    ]


@rule("ОР-2", RETURN)
def rule_or_2(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    amount = c.d(doc.get("amount"))
    if amount <= 0:
        return []
    return [
        {
            "cr": OFF_BALANCE,
            # 01 has only «Контрагенти» in the chart: the lessor, without the contract
            "cr_subconto": build(OFF_BALANCE, counterparty=_lease(doc).get("counterparty")),
            "amount": c.base(doc, amount),
            "content": "Повернено орендоване майно",
        }
    ]


def _rent_lease(row) -> dict:
    return (
        frappe.db.get_value(
            "Lease Agreement", c.field(row, "lease"), ["counterparty", "contract", "income_expense_item", "department"], as_dict=True
        )
        or {}
    )


def _has_lease(ctx: PostingContext) -> bool:
    return bool(ctx.row) and bool(c.field(ctx.row, "lease"))


@rule("ОР-3", RENT, source="table:leases", when=_has_lease)
def rule_or_3(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    amount = c.d(c.field(row, "amount_net") if c.payer(doc) else c.field(row, "amount"))
    if amount <= 0:
        return []
    lease = _rent_lease(row)
    item = lease.get("income_expense_item")
    expense = account_for("income_expense", doc.organization, obj=item).account
    # the rent owed to the lessor: a credit balance (685 for the contract «Інше» of a lease)
    credit, credit_subconto, currency = c.settlements(
        doc, lease.get("contract"), lease.get("counterparty") or c.field(row, "counterparty"), sign="credit"
    )
    entry = {
        "dr": expense,
        "dr_subconto": c.lenient(expense, income_expense_item=item, department=lease.get("department")),
        "cr": credit,
        "cr_subconto": credit_subconto,
        "amount": amount,
        "content": "Орендна плата за місяць",
    }
    return [c.add_currency(entry, "cr", currency, amount) if currency else entry]


@rule("ОР-4", RENT, source="table:leases", when=lambda ctx: _has_lease(ctx) and c.payer(ctx.doc) and c.d(c.field(ctx.row, "vat_amount")) != 0)
def rule_or_4(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    vat = c.d(c.field(row, "vat_amount"))
    lease = _rent_lease(row)
    counterparty = lease.get("counterparty") or c.field(row, "counterparty")
    credit, credit_subconto, currency = c.settlements(doc, lease.get("contract"), counterparty, sign="credit")
    entry = {
        "dr": c.VAT_CREDIT,
        "dr_subconto": build(c.VAT_CREDIT, counterparty=counterparty, settlement_document=(doc.doctype, doc.name)),
        "cr": credit,
        "cr_subconto": credit_subconto,
        "amount": vat,
        "content": "ПДВ з орендної плати",
    }
    return [c.add_currency(entry, "cr", currency, vat) if currency else entry]
