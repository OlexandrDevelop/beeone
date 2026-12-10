# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules of tolling: Processor Report (Звіт переробника) ПЕР-1…ПЕР-4 (BUH-262), Toller Report (Звіт давальцю) ДЗ-1…ДЗ-3 (BUH-263).

Source of truth: docs/бухоблік/проводки-документів.md («виробництво»), docs/виробництво/звіт-переробника.md, docs/виробництво/звіт-давальцю.md.

- ПЕР-1: Дт 23 (НГ = category of the first product; СДВ = «Давальницька переробка»; П empty) Кт 206 (Н; С = `processor_warehouse`) per raw-material row
  on `cost`, quantity in the credit.
- ПЕР-2: Дт 23 (the same) Кт РО(розрахунки, Д) (К; Д; ДР = this document): `processing_fee` (a non-payer — `+ vat_amount`).
- ПЕР-3: VAT payer and `vat_amount` > 0: Дт 644 (К; ДР) Кт РО(розрахунки, Д): `vat_amount`.
- ПЕР-4: Дт РО(запаси, Н, С) (С = `warehouse`) Кт 23 (the same) per product row on `cost`, quantity in the debit.

- ДЗ-1: one-sided Кт 022 (Н; К = замовник) per raw-material row (ТЧ «Витрачена сировина»), quantity in the credit.
- ДЗ-2: Дт РО(розрахунки, Д) (К; Д; ДР = цей документ) Кт РО(дохід, `service_item`) (НГ): `processing_fee + vat_amount`.
- ДЗ-3: VAT payer and `vat_amount` > 0: Дт РО(дохід) (НГ) Кт 643 (К; ДР): `vat_amount`.
"""

from decimal import Decimal

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.subconto import build
from beeone_app.ledger.resolver import account_for

PROCESSOR_REPORT = "Processor Report"
TOLLER_REPORT = "Toller Report"
RAW_MATERIAL_ACCOUNT = "206"
PRODUCTION_ACCOUNT = "23"
OFF_BALANCE_PROCESSING = "022"


def _production_subconto(doc) -> dict:
    """Subconto of 23 for the report: the category of the first product, «Давальницька переробка», no department."""
    products = [r for r in doc.get("products") or [] if r.get("item")]
    category = c.category(products[0].item) if products else None
    return c.lenient(PRODUCTION_ACCOUNT, item_category=category, income_expense_item=c.predefined_item("toll_processing"))


@rule("ПЕР-1", PROCESSOR_REPORT, source="table:materials_used", when=lambda ctx: bool(ctx.row))
def rule_per_1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    item = c.field(row, "item")
    amount = c.base(doc, c.d(c.field(row, "cost")))
    if not item or amount <= 0:
        return []
    return [
        {
            "dr": PRODUCTION_ACCOUNT,
            "dr_subconto": _production_subconto(doc),
            "cr": RAW_MATERIAL_ACCOUNT,
            "cr_subconto": build(RAW_MATERIAL_ACCOUNT, item=item, warehouse=doc.get("processor_warehouse")),
            "amount": amount,
            "qty_cr": float(c.d(c.field(row, "quantity"))),
            "content": "Списано давальницьку сировину",
        }
    ]


@rule("ПЕР-2", PROCESSOR_REPORT)
def rule_per_2(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    total = c.d(doc.get("processing_fee"))
    if not c.payer(doc):
        total += c.d(doc.get("vat_amount"))
    if total <= 0:
        return []
    cr, cr_subconto, currency = c.settlements(doc, doc.get("contract"), doc.get("counterparty"), sign="credit")
    entry = {
        "dr": PRODUCTION_ACCOUNT,
        "dr_subconto": _production_subconto(doc),
        "cr": cr,
        "cr_subconto": cr_subconto,
        "amount": c.base(doc, total),
        "content": "Послуги переробника",
    }
    return [c.add_currency(entry, "cr", currency, total)]


def _when_per_3(ctx: PostingContext) -> bool:
    return c.payer(ctx.doc) and c.d(ctx.doc.get("vat_amount")) > 0


@rule("ПЕР-3", PROCESSOR_REPORT, when=_when_per_3)
def rule_per_3(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    vat = c.d(doc.get("vat_amount"))
    if vat <= Decimal(0):
        return []
    cr, cr_subconto, currency = c.settlements(doc, doc.get("contract"), doc.get("counterparty"), sign="credit")
    dr = c.VAT_CREDIT
    entry = {
        "dr": dr,
        "dr_subconto": build(dr, counterparty=doc.get("counterparty"), settlement_document=(doc.doctype, doc.name)),
        "cr": cr,
        "cr_subconto": cr_subconto,
        "amount": c.base(doc, vat),
        "content": "ПДВ з послуг переробника",
    }
    return [c.add_currency(entry, "cr", currency, vat)]


@rule("ПЕР-4", PROCESSOR_REPORT, source="table:products", when=lambda ctx: bool(ctx.row))
def rule_per_4(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    item = c.field(row, "item")
    amount = c.base(doc, c.d(c.field(row, "cost")))
    if not item or amount <= 0:
        return []
    warehouse = doc.get("warehouse")
    dr = account_for("stock", doc.organization, obj=item, warehouse=warehouse).account
    return [
        {
            "dr": dr,
            "dr_subconto": build(dr, item=item, warehouse=warehouse),
            "cr": PRODUCTION_ACCOUNT,
            "cr_subconto": _production_subconto(doc),
            "amount": amount,
            "qty_dr": float(c.d(c.field(row, "quantity"))),
            "content": "Оприбуткування продукції з переробки",
        }
    ]


def _revenue(doc) -> tuple[str, dict]:
    item = doc.get("service_item")
    account = account_for("revenue", doc.organization, obj=item).account
    return account, c.lenient(account, item_category=c.category(item))


@rule("ДЗ-1", TOLLER_REPORT, source="table:materials_used", when=lambda ctx: bool(ctx.row))
def rule_dz_1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    item = c.field(row, "item")
    amount = c.base(doc, c.d(c.field(row, "amount")))
    if not item or amount <= 0:
        return []
    return [
        {
            "cr": OFF_BALANCE_PROCESSING,
            "cr_subconto": build(OFF_BALANCE_PROCESSING, item=item, counterparty=doc.counterparty),
            "amount": amount,
            "qty_cr": float(c.d(c.field(row, "quantity"))),
            "content": "Використано давальницьку сировину",
        }
    ]


@rule("ДЗ-2", TOLLER_REPORT)
def rule_dz_2(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    total = c.d(doc.get("processing_fee")) + c.d(doc.get("vat_amount"))
    if total <= 0:
        return []
    dr, dr_subconto, currency = c.settlements(doc, doc.contract, doc.counterparty, sign="debit")
    cr, cr_subconto = _revenue(doc)
    entry = {
        "dr": dr,
        "dr_subconto": dr_subconto,
        "cr": cr,
        "cr_subconto": cr_subconto,
        "amount": c.base(doc, total),
        "content": "Дохід від послуг переробки",
    }
    return [c.add_currency(entry, "dr", currency, total)]


def _when_dz_3(ctx: PostingContext) -> bool:
    return c.payer(ctx.doc) and c.d(ctx.doc.get("vat_amount")) > 0


@rule("ДЗ-3", TOLLER_REPORT, when=_when_dz_3)
def rule_dz_3(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    vat = c.d(doc.get("vat_amount"))
    if vat <= Decimal(0):
        return []
    dr, dr_subconto = _revenue(doc)
    cr = c.VAT_LIABILITY
    return [
        {
            "dr": dr,
            "dr_subconto": dr_subconto,
            "cr": cr,
            "cr_subconto": build(cr, counterparty=doc.counterparty, settlement_document=(doc.doctype, doc.name)),
            "amount": c.base(doc, vat),
            "content": "ПДВ з послуг переробки",
        }
    ]
