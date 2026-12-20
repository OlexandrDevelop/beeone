# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules of the subsystem «роздріб»: ЗРП-1…7, ПЧ-1…3, СВВ-1, СВВ-2 (T-2267).

Source of truth: docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › роздріб»).
The receipt and the shift write no entries: the retail sales report carries the revenue of the shift (ЗРП-4 reads the stock
movements of a non-automated report, ЗРП-7 those of the receipts of the shift of an automated one), the return by a receipt (ПЧ) carries the returns.

- Retail Sales Report Doc: the revenue of every row is split between the cash (Дт 301) and the card payments (Дт 333) in
  proportion to the payments of the report; the VAT, the cost, the cash difference of the shift.
- POS Return: the reverse entries of the sale, paid back in cash (Кт 301) or to the card (Кт 333).
- POS Cash Movement: service deposit / withdrawal between the cash box of the organization and the cash box of the register.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.subconto import build
from beeone_app.ledger.resolver import account_for

REPORT = "Retail Sales Report Doc"
POS_RETURN = "POS Return"
CASH_MOVEMENT = "POS Cash Movement"
RETAIL_CUSTOMER_TIN = "retail_customer"
CARD_RECEIVABLE = "333"
OTHER_MONTH_ACCOUNT = "704"


def _row_total(row) -> Decimal:
    return c.d(c.field(row, "total")) or c.d(c.field(row, "amount")) + c.d(c.field(row, "vat_amount"))


def _rows(doc) -> list:
    return [row for row in doc.get("inventory") or [] if c.field(row, "item")]


def _retail_customer(doc):
    """«Роздрібний покупець»: the counterparty of the document or of the register of the point."""
    value = doc.get("counterparty")
    if value:
        return value
    register = doc.get("pos_register")
    return frappe.db.get_value("POS Register", register, "retail_customer") if register else None


def _acquirer(terminal):
    return frappe.db.get_value("Acquiring Terminal", terminal, "acquirer") if terminal else None


def _revenue(doc, item):
    account = account_for("revenue", doc.organization, obj=item).account
    return account, build(account, item_category=c.category(item))


def _card_rows(doc) -> list:
    return [row for row in doc.get("card_payments") or [] if c.d(c.field(row, "amount")) > 0]


def _card_matrix(doc) -> list[list[Decimal]]:
    """[row of `_rows`][card of `_card_rows`]: the part of the row total paid by each card payment of the report (T-2823).

    The amount of a card (capped by the sales) is shared by the rows in proportion to their totals, half-up, and its rounding
    difference goes to the largest row (``fix_rounding``): Σ of the rows of a card = the card amount of the report."""
    from beeone_app.ledger.postings.amounts import fix_rounding

    rows, cards = _rows(doc), _card_rows(doc)
    totals = [_row_total(row) for row in rows]
    sales = sum(totals, Decimal(0))
    matrix = [[Decimal(0) for _ in cards] for _ in rows]
    parts = [c.d(c.field(card, "amount")) for card in cards]
    paid = sum(parts, Decimal(0))
    if not sales or not paid:
        return matrix
    scale = min(paid, sales) / paid
    for index, part in enumerate(parts):
        card_total = (part * scale).quantize(c.CENT, rounding=ROUND_HALF_UP)
        entries = [{"amount": (card_total * total / sales).quantize(c.CENT, rounding=ROUND_HALF_UP)} for total in totals]
        fix_rounding(entries, card_total)
        for number, entry in enumerate(entries):
            matrix[number][index] = entry["amount"]
    return matrix


def _row_number(doc, row) -> int:
    for number, other in enumerate(_rows(doc)):
        if other is row:
            return number
    return -1


def _card_parts(doc, row) -> list[Decimal]:
    """Share of the row total paid by each card payment of the report (the cash share is the rest)."""
    number = _row_number(doc, row)
    if number < 0:
        return [Decimal(0) for _ in _card_rows(doc)]
    flags = getattr(doc, "flags", None)
    cache = flags.setdefault("ledger_allocations", {}) if flags is not None else {}
    if "ЗРП" not in cache:
        cache["ЗРП"] = _card_matrix(doc)
    return cache["ЗРП"][number]


def _cash_part(doc, row) -> Decimal:
    return _row_total(row) - sum(_card_parts(doc, row), Decimal(0))


# ---------------------------------------------------------------- ЗРП


@rule("ЗРП-1", REPORT, source="table:inventory", when=lambda ctx: bool(ctx.row) and bool(c.field(ctx.row, "item")))
def rule_zrp_1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    amount = _cash_part(doc, row)
    if amount <= 0:
        return []
    box = doc.get("cash_box")
    cr, cr_subconto = _revenue(doc, c.field(row, "item"))
    return [
        {
            "dr": "301",
            "dr_subconto": c.lenient("301", cash_box=c.cash_box_pair(box), cash_flow_item=c.cash_flow("customer_receipts")),
            "cr": cr,
            "cr_subconto": cr_subconto,
            "amount": amount,
            "content": "Роздрібна виручка (готівка)",
        }
    ]


@rule("ЗРП-2", REPORT, source="table:card_payments", when=lambda ctx: bool(ctx.row) and c.d(c.field(ctx.row, "amount")) > 0)
def rule_zrp_2(ctx: PostingContext) -> list[dict]:
    doc, card = ctx.doc, ctx.row
    index = list(doc.get("card_payments") or []).index(card) if card in (doc.get("card_payments") or []) else 0
    acquirer = _acquirer(c.field(card, "acquiring_contract"))
    entries = []
    for row in _rows(doc):
        amount = _card_parts(doc, row)[index]
        if amount <= 0:
            continue
        cr, cr_subconto = _revenue(doc, c.field(row, "item"))
        entries.append(
            {
                "dr": CARD_RECEIVABLE,
                "dr_subconto": c.lenient(CARD_RECEIVABLE, counterparty=acquirer, cash_flow_item=c.cash_flow("customer_receipts")),
                "cr": cr,
                "cr_subconto": cr_subconto,
                "amount": amount,
                "content": "Роздрібна виручка (картки)",
            }
        )
    return entries


@rule("ЗРП-3", REPORT, source="table:inventory", when=lambda ctx: bool(ctx.row) and c.payer(ctx.doc) and c.d(c.field(ctx.row, "vat_amount")) != 0)
def rule_zrp_3(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    dr, dr_subconto = _revenue(doc, c.field(row, "item"))
    return [
        {
            "dr": dr,
            "dr_subconto": dr_subconto,
            "cr": c.VAT_LIABILITY,
            "cr_subconto": build(c.VAT_LIABILITY, counterparty=_retail_customer(doc), settlement_document=(doc.doctype, doc.name)),
            "amount": c.d(c.field(row, "vat_amount")),
            "content": "ПДВ з роздрібної виручки",
        }
    ]


def _automated(doc) -> bool:
    return doc.get("operation_kind") == "automated"


@rule("ЗРП-4", REPORT, source="register:Stock", when=lambda ctx: not _automated(ctx.doc) and c.is_stock_expense(ctx.row))
def rule_zrp_4(ctx: PostingContext) -> list[dict]:
    doc, item = ctx.doc, c.field(ctx.row, "item")
    dr = account_for("cost_of_sales", doc.organization, obj=item).account
    return c.stock_credit(ctx, dr, build(dr, item_category=c.category(item)), "Собівартість роздрібних продажів")


def _receipt_stock_rows(doc) -> list:
    """Expense movements of the register «Запаси» written by the fiscalized receipts of the shift of the report (T-3020)."""
    if not doc.get("shift"):
        return []
    return frappe.db.sql(
        """select s.item, s.warehouse, s.qty, s.amount, s.line_no, s.registrar from `tabStock` s
        join `tabPOS Receipt` r on r.name = s.registrar
        where s.registrar_type = 'POS Receipt' and r.shift = %(shift)s and r.docstatus = 1
            and r.receipt_status = 'fiscalized' and s.qty < 0
        order by r.creation, s.line_no""",
        {"shift": doc.get("shift")},
        as_dict=True,
    )


@rule("ЗРП-7", REPORT, when=lambda ctx: _automated(ctx.doc))
def rule_zrp_7(ctx: PostingContext) -> list[dict]:
    """The automated report writes no «Запаси» itself: the cost of the sales is taken from the movements of the receipts of
    the shift (П(С)БО 9 п. 22, Інструкція №291: Дт 902 Кт 282); a return is posted by its own ПЧ-3, so the cost is gross."""
    entries = []
    # К1 passes the one corrected movement of a receipt; the posting takes all the movements of the shift
    movement = ctx.extra.get("movement")
    for row in [movement] if movement else _receipt_stock_rows(ctx.doc):
        row = frappe._dict(row)
        if not c.is_stock_expense(row):
            continue
        item = row.item
        dr = account_for("cost_of_sales", ctx.doc.organization, obj=item).account
        row_ctx = PostingContext(ctx.doc, row, "register:Stock")
        entries.extend(c.stock_credit(row_ctx, dr, build(dr, item_category=c.category(item)), "Собівартість роздрібних продажів"))
    return entries


@rule("ЗРП-5", REPORT, when=lambda ctx: c.d(ctx.doc.get("cash_difference")) < 0)
def rule_zrp_5(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    return [
        {
            "dr": "947",
            "dr_subconto": c.lenient("947", income_expense_item=c.predefined_item("shortage"), department=doc.get("store")),
            "cr": "301",
            "cr_subconto": c.lenient("301", cash_box=c.cash_box_pair(doc.get("cash_box"))),
            "amount": abs(c.d(doc.cash_difference)),
            "content": "Нестача готівки при закритті зміни",
        }
    ]


@rule("ЗРП-6", REPORT, when=lambda ctx: c.d(ctx.doc.get("cash_difference")) > 0)
def rule_zrp_6(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    return [
        {
            "dr": "301",
            "dr_subconto": c.lenient("301", cash_box=c.cash_box_pair(doc.get("cash_box"))),
            "cr": "719",
            "cr_subconto": c.lenient("719", income_expense_item=c.predefined_item("surplus_income")),
            "amount": c.d(doc.cash_difference),
            "content": "Надлишок готівки при закритті зміни",
        }
    ]


# ---------------------------------------------------------------- ПЧ


def _same_month(doc) -> bool:
    """A return in the month of the sale reduces the income; a return in another month is a deduction (704)."""
    receipt = doc.get("receipt")
    sold = frappe.db.get_value("POS Receipt", receipt, "posting_date") if receipt else None
    if not sold:
        return True
    sold, returned = frappe.utils.getdate(sold), frappe.utils.getdate(doc.posting_date)
    return (sold.year, sold.month) == (returned.year, returned.month)


def _income_side(doc, item) -> tuple[str, dict]:
    if _same_month(doc):
        return _revenue(doc, item)
    return OTHER_MONTH_ACCOUNT, build(OTHER_MONTH_ACCOUNT, item_category=c.category(item))


def _payment_sides(doc) -> list[tuple[str, dict, Decimal]]:
    """The credit side of the return per payment of the return: the cash box of the register or the card acquirer."""
    sides = []
    register = doc.get("pos_register")
    values = frappe.db.get_value("POS Register", register, ["cash_box", "acquiring_contract"], as_dict=True) if register else None
    for payment in doc.get("payments") or []:
        amount = c.d(c.field(payment, "amount"))
        if amount <= 0 or c.field(payment, "payment_kind") == "bonus":
            continue
        if c.field(payment, "payment_kind") == "card":
            account = CARD_RECEIVABLE
            subconto = c.lenient(account, counterparty=_acquirer(values and values.acquiring_contract), cash_flow_item=c.cash_flow("customer_receipts"))
        else:
            account = "301"
            subconto = c.lenient(account, cash_box=c.cash_box_pair(values and values.cash_box), cash_flow_item=c.cash_flow("customer_receipts"))
        sides.append((account, subconto, amount))
    return sides


@rule("ПЧ-1", POS_RETURN, source="table:inventory", when=lambda ctx: bool(ctx.row) and bool(c.field(ctx.row, "item")))
def rule_pch_1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    sides = _payment_sides(doc)
    total = _row_total(row)
    if not sides or total <= 0:
        return []
    dr, dr_subconto = _income_side(doc, c.field(row, "item"))
    parts = c.split(total, [amount for _a, _s, amount in sides])
    return [
        {
            "dr": dr,
            "dr_subconto": dr_subconto,
            "cr": account,
            "cr_subconto": subconto,
            "amount": part,
            "content": "Повернення роздрібного продажу",
        }
        for (account, subconto, _amount), part in zip(sides, parts)
        if part > 0
    ]


@rule("ПЧ-2", POS_RETURN, source="table:inventory", when=lambda ctx: bool(ctx.row) and c.payer(ctx.doc) and c.d(c.field(ctx.row, "vat_amount")) != 0)
def rule_pch_2(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    cr, cr_subconto = _income_side(doc, c.field(row, "item"))
    return [
        {
            "dr": c.VAT_LIABILITY,
            "dr_subconto": build(c.VAT_LIABILITY, counterparty=_retail_customer(doc), settlement_document=(doc.doctype, doc.name)),
            "cr": cr,
            "cr_subconto": cr_subconto,
            "amount": c.d(c.field(row, "vat_amount")),
            "content": "ПДВ при поверненні",
        }
    ]


@rule("ПЧ-3", POS_RETURN, source="register:Stock", when=lambda ctx: c.is_stock_receipt(ctx.row))
def rule_pch_3(ctx: PostingContext) -> list[dict]:
    doc, item = ctx.doc, c.field(ctx.row, "item")
    cr = account_for("cost_of_sales", doc.organization, obj=item).account
    return c.stock_debit(ctx, cr, build(cr, item_category=c.category(item)), "Повернення собівартості")


# ---------------------------------------------------------------- СВВ


def _cash_side(account_box, currency) -> tuple[str, dict]:
    account = c.cash_account(currency)
    return account, c.lenient(account, cash_box=c.cash_box_pair(account_box))


def _movement(ctx: PostingContext, content: str, *, deposit: bool) -> list[dict]:
    doc = ctx.doc
    amount = c.d(doc.get("amount"))
    if amount <= 0:
        return []
    register = doc.get("pos_register")
    register_box = frappe.db.get_value("POS Register", register, "cash_box") if register else None
    currency = doc.get("currency")
    register_account, register_subconto = _cash_side(register_box, currency)
    organization_account, organization_subconto = _cash_side(doc.get("cash_box"), currency)
    base = c.base(doc, amount)
    if deposit:
        dr, dr_subconto, cr, cr_subconto = register_account, register_subconto, organization_account, organization_subconto
    else:
        dr, dr_subconto, cr, cr_subconto = organization_account, organization_subconto, register_account, register_subconto
    entry = {"dr": dr, "dr_subconto": dr_subconto, "cr": cr, "cr_subconto": cr_subconto, "amount": base, "content": content}
    if c.is_foreign(currency):
        entry.update(currency_dr=currency, currency_amount_dr=amount, currency_cr=currency, currency_amount_cr=amount)
    return [entry]


@rule("СВВ-1", CASH_MOVEMENT, when=lambda ctx: c.kind(ctx.doc) == "service_in")
def rule_svv_1(ctx: PostingContext) -> list[dict]:
    return _movement(ctx, "Службове внесення в касу РРО", deposit=True)


@rule("СВВ-2", CASH_MOVEMENT, when=lambda ctx: c.kind(ctx.doc) == "service_out")
def rule_svv_2(ctx: PostingContext) -> list[dict]:
    return _movement(ctx, "Службова видача з каси РРО", deposit=False)
