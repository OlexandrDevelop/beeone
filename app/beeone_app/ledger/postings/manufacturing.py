# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules of the subsystem «виробництво»: ВР-1…ВР-4, РЗ-1 (T-2267).

Source of truth: docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › виробництво»).

- Production «Складання»: ВР-1 materials Дт 23 Кт stock (cost of the expense of the register «Запаси»); ВР-2 output Дт stock
  Кт 23 (cost of the receipt, refined by К1 / К3).
- Production «Розбирання»: ВР-3 the source item Дт 23 Кт stock; ВР-4 the components Дт stock Кт 23.
- Material Allocation: РЗ-1 Дт 23 (НГ продукції) Кт 23 (НГ порожня) — the share of the costs given to the product.
"""

from decimal import Decimal

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.subconto import build

PRODUCTION = "Production"
ALLOCATION = "Material Allocation"
ACCOUNT = "23"
ASSEMBLY, DISASSEMBLY = "assembly", "disassembly"


def _is_assembly(doc) -> bool:
    return c.kind(doc) in (None, "", ASSEMBLY)


def _product_category(doc, row):
    """Item category of the product the movement belongs to: by `product_row` of the material row, else the first product."""
    products = doc.get("products") or []
    product = None
    for material in doc.get("materials") or []:
        if c.field(material, "item") == c.field(row, "item") and c.field(material, "product_row"):
            index = int(c.field(material, "product_row")) - 1
            product = products[index] if 0 <= index < len(products) else None
            break
    if product is None and products:
        product = products[0]
    return c.category(c.field(product, "item")) if product else None


def _production_subconto(doc, category):
    return c.lenient(ACCOUNT, item_category=category, income_expense_item=c.predefined_item("materials"), department=doc.get("department"))




@rule("ВР-1", PRODUCTION, source="register:Stock", when=lambda ctx: _is_assembly(ctx.doc) and c.is_stock_expense(ctx.row))
def rule_vr_1(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    subconto = _production_subconto(doc, _product_category(doc, ctx.row))
    return c.stock_credit(ctx, ACCOUNT, subconto, "Списання матеріалів у виробництво")


@rule("ВР-2", PRODUCTION, source="register:Stock", when=lambda ctx: _is_assembly(ctx.doc) and c.is_stock_receipt(ctx.row))
def rule_vr_2(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    subconto = _production_subconto(doc, c.category(c.field(ctx.row, "item")))
    return c.stock_debit(ctx, ACCOUNT, subconto, "Випуск продукції")


@rule("ВР-3", PRODUCTION, source="register:Stock", when=lambda ctx: c.kind(ctx.doc) == DISASSEMBLY and c.is_stock_expense(ctx.row))
def rule_vr_3(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    subconto = _production_subconto(doc, c.category(c.field(ctx.row, "item")))
    return c.stock_credit(ctx, ACCOUNT, subconto, "Розбирання: списання")


@rule("ВР-4", PRODUCTION, source="register:Stock", when=lambda ctx: c.kind(ctx.doc) == DISASSEMBLY and c.is_stock_receipt(ctx.row))
def rule_vr_4(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    subconto = _production_subconto(doc, _product_category(doc, ctx.row) or c.category(c.field(ctx.row, "item")))
    return c.stock_debit(ctx, ACCOUNT, subconto, "Розбирання: оприбуткування складових")


def _product_amount(doc, row) -> Decimal:
    """The sum of the product row: the total of its parts by the cost rows — the same split as the register «Незавершене
    виробництво» makes (round(amount × share) per cost row, the kopeck rest on the last product), so account 23 and the
    register agree to the kopeck (T-3042; П(С)БО 16 п. 16-17, Інструкція № 291 рах. 23)."""
    from beeone_app.manufacturing.doctype.material_allocation.material_allocation_movements import distribution

    products = doc.get("products") or []
    number = next((no for no, product in enumerate(products, start=1) if product is row), None)
    if number is None:
        number = int(c.field(row, "idx") or 0)
    return sum((part for _cost, no, part in distribution(doc) if no == number), Decimal(0))


@rule("РЗ-1", ALLOCATION, source="table:products", when=lambda ctx: bool(ctx.row) and bool(c.field(ctx.row, "item")))
def rule_rz_1(ctx: PostingContext) -> list[dict]:
    """The sum of the row: the total of the allocated costs by the share of the product."""
    doc, row = ctx.doc, ctx.row
    amount = _product_amount(doc, row)
    if amount <= 0:
        return []
    materials = c.predefined_item("materials")
    return [
        {
            "dr": ACCOUNT,
            "dr_subconto": c.lenient(ACCOUNT, item_category=c.category(c.field(row, "item")), income_expense_item=materials, department=doc.get("department")),
            "cr": ACCOUNT,
            "cr_subconto": c.lenient(ACCOUNT, income_expense_item=materials, department=doc.get("department")),
            "amount": amount,
            "content": "Розподіл матеріалів на продукцію",
        }
    ]
