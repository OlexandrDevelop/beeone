# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Posting rules of the subsystem «пдв»: ПДВ-1…ПДВ-5 (T-2267).

Source of truth: docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › пдв»), А7.
Only the documents of this subsystem write the tax liabilities (Дт 643 Кт 641) and the tax credit (Дт 641 Кт 644); the sales
and purchase documents write only 643 / 644 against the income / the settlements, so the balance of 643 and 644 shows the
difference between the first event and the tax documents.

- Tax Invoice: ПДВ-1 shipment / summary of the month (the first event is the base document), ПДВ-2 prepayment (the payment).
- Tax Invoice Adjustment: ПДВ-3 the delta of VAT (a negative one is a storno).
- Incoming Tax Invoice: ПДВ-4 invoice / import registered in ЄРПН, ПДВ-5 the received adjustment. The credit is the VAT
  to be credited: full, a share, or none (`credit_kind`).
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.subconto import build

INVOICE = "Tax Invoice"
ADJUSTMENT = "Tax Invoice Adjustment"
INCOMING = "Incoming Tax Invoice"
TAX_ACCOUNT = "641"
VAT_TAX = "vat"


def _vat_tax() -> str | None:
    return frappe.db.get_value("Tax Kind", {"code": VAT_TAX}) or (VAT_TAX if frappe.db.exists("Tax Kind", VAT_TAX) else None)


def _document(doc, type_field: str, name_field: str) -> tuple[str, str]:
    """The settlement document of the entry: the document the tax invoice refers to, else the invoice itself."""
    if doc.get(type_field) and doc.get(name_field):
        return doc.get(type_field), doc.get(name_field)
    for row in doc.get("bases") or []:
        if c.field(row, "document_type") and c.field(row, "document"):
            return c.field(row, "document_type"), c.field(row, "document")
    return doc.doctype, doc.name


def _liability(doc, amount: Decimal, document, content: str) -> list[dict]:
    if amount == 0:
        return []
    return [
        {
            "dr": c.VAT_LIABILITY,
            "dr_subconto": build(c.VAT_LIABILITY, counterparty=doc.get("counterparty"), settlement_document=document),
            "cr": TAX_ACCOUNT,
            "cr_subconto": build(TAX_ACCOUNT, tax_kind=_vat_tax()),
            "amount": amount,
            "content": content,
        }
    ]


def _payer(doc) -> bool:
    return c.payer(doc)


@rule("ПДВ-1", INVOICE, when=lambda ctx: c.kind(ctx.doc) in ("shipment", "summary_month") and _payer(ctx.doc))
def rule_pdv_1(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    return _liability(doc, c.d(doc.get("total_vat")), _document(doc, "base_document_type", "base_document"), "Податкове зобов'язання з ПДВ")


@rule("ПДВ-2", INVOICE, when=lambda ctx: c.kind(ctx.doc) == "prepayment" and _payer(ctx.doc))
def rule_pdv_2(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    return _liability(doc, c.d(doc.get("total_vat")), _document(doc, "base_document_type", "base_document"), "Податкове зобов'язання з авансу")


@rule("ПДВ-3", ADJUSTMENT, when=lambda ctx: _payer(ctx.doc))
def rule_pdv_3(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    return _liability(doc, c.d(doc.get("delta_vat")), _document(doc, "base_document_type", "base_document"), "Коригування податкового зобов'язання")


def _credit_amount(doc, vat: Decimal) -> Decimal:
    kind = doc.get("credit_kind")
    if kind == "none":
        return Decimal(0)
    if kind == "pro_rata":
        return (vat * c.d(doc.get("credit_share")) / Decimal(100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return vat


def _credit(doc, vat: Decimal, content: str) -> list[dict]:
    amount = _credit_amount(doc, vat)
    if amount == 0 or not doc.get("erpn_reg_number"):
        return []
    document = _document(doc, "purchase_document_type", "purchase_document")
    return [
        {
            "dr": TAX_ACCOUNT,
            "dr_subconto": build(TAX_ACCOUNT, tax_kind=_vat_tax()),
            "cr": c.VAT_CREDIT,
            "cr_subconto": build(c.VAT_CREDIT, counterparty=doc.get("counterparty"), settlement_document=document),
            "amount": amount,
            "content": content,
        }
    ]


@rule("ПДВ-4", INCOMING, when=lambda ctx: c.kind(ctx.doc) in ("invoice", "import") and _payer(ctx.doc))
def rule_pdv_4(ctx: PostingContext) -> list[dict]:
    return _credit(ctx.doc, c.d(ctx.doc.get("total_vat")), "Податковий кредит з ПДВ")


@rule("ПДВ-5", INCOMING, when=lambda ctx: c.kind(ctx.doc) == "adjustment" and _payer(ctx.doc))
def rule_pdv_5(ctx: PostingContext) -> list[dict]:
    return _credit(ctx.doc, c.d(ctx.doc.get("total_vat")), "Коригування податкового кредиту")
