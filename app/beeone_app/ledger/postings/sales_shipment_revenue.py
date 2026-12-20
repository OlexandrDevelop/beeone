# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules for Sales Shipment: revenue, advance offset, VAT, consignor goods — ВН-1, ВН-2, ВН-3, ВН-К1 (BUH-211).

Source of truth:
- docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › продажі (ВН)»)
- tasks/бухоблік/BUH-211-sales-shipment-revenue.md
- docs/продажі/видаткова-накладна.md

Rules (operation «Продаж», `operation_kind` = `sale`):
- ВН-1: Дт РО(розрахунки, Д) (К; Д; ДР = ця накладна) Кт РО(дохід, Н) (НГ); the row total with VAT, source: ТЧ «Запаси»
  (own rows only). Content: «Дохід від реалізації».
- ВН-2: Дт РО(аванси, Д) (К; Д; ДР авансу) Кт РО(розрахунки, Д) (К; Д; ДР = ця накладна); the amount of the advance offset
  at the rate of the advance, source: Рег «Розрахунки з покупцями». Content: «Залік авансу покупця».
- ВН-3: VAT payer, `vat_amount` ≠ 0: Дт РО(дохід, Н) (НГ) Кт 643 (К; ДР = ця накладна); source: ТЧ «Запаси» (own rows only).
  Content: «ПДВ з доходу».
- ВН-К1: row with `stock_owner` = «Прийняті на комісію»: Дт РО(розрахунки, Д) (К покупця; Д; ДР) Кт 685 (К = комітент; Д);
  the row total with VAT. ВН-1 and ВН-3 are not written for such a row. Content: «Виручка комітента від продажу».
- ВН-К2 (T-3027, ПКУ ст. 189.4): a VAT payer, a taxable shipment, a consigned row with `vat_amount` ≠ 0: Дт 685 (К = комітент; Д)
  Кт 643 (К = покупець; ДР = ця накладна) — the VAT of the whole sale (6432 / 6431 by the first event, as ВН-3).
  Content: «ПДВ з продажу товарів комітента».

ВН-4…ВН-8 are other tasks (BUH-212). Equal entries are collapsed by the writer (А1, п. 4).

T-2821 (ПКУ ст. 188.1, a VAT payer, `vat_taxation` «Оподатковується», not a document carried over from 1С):
- ВН-3 is written only for a taxable shipment (`vat_taxation` not «Не оподатковується» / «Експорт»), as АВР-3 and ПП-3.
- ВН-9: a row sold below its cost (the price of the acquisition) or given free: the VAT of the difference between the cost
  and the amount without VAT — Дт 949 Кт 643 (К; ДР = ця накладна); the posting warns.
- ВН-10: the cost of a row given free (the row amount is 0) is an other expense, not the cost of sales: Дт 949 Кт РО(собівартість).
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.company.settings import get_setting
from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings.amounts import to_base
from beeone_app.ledger.postings.subconto import build
from beeone_app.ledger.postings.vat_flags import is_vat_payer
from beeone_app.ledger.resolver import account_for

DOCTYPE = "Sales Shipment"
SALE = "sale"
CONSIGNED = "consigned"
COMMISSION_PAYABLE = "685"
VAT_LIABILITY = "643"


def _d(val) -> Decimal:
    return Decimal(str(val or 0))


def _field(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    if hasattr(obj, "get"):
        return obj.get(name)
    return getattr(obj, name, None)


def _is_sale(doc) -> bool:
    return (doc.get("operation_kind") or SALE) == SALE


def _is_consigned(row) -> bool:
    return _field(row, "stock_owner") == CONSIGNED


def _own_row_of(doc, row) -> bool:
    return _is_sale(doc) and not _is_consigned(row)


def _consigned_row_of(doc, row) -> bool:
    return _is_sale(doc) and _is_consigned(row)


def _own_row(ctx: PostingContext) -> bool:
    return bool(ctx.row) and _is_sale(ctx.doc) and not _is_consigned(ctx.row)


def _consigned_row(ctx: PostingContext) -> bool:
    return bool(ctx.row) and _is_sale(ctx.doc) and _is_consigned(ctx.row)


def _accounting_currency() -> str:
    return get_setting("accounting_currency") or "UAH"


def _foreign_currency(contract: str | None) -> str | None:
    """Settlement currency of the contract when it is not the accounting currency."""
    if not contract:
        return None
    currency = frappe.db.get_value("Counterparty Contract", contract, "settlement_currency")
    return currency if currency and currency != _accounting_currency() else None


def _item_category(item: str | None) -> str | None:
    return frappe.db.get_value("Item", item, "category") if item else None


def _row_total(doc, row) -> Decimal:
    """Row amount with VAT: `total`, or `amount` (+ `vat_amount`) when the total is not filled."""
    total = _d(_field(row, "total"))
    if total:
        return total
    amount, vat = _d(_field(row, "amount")), _d(_field(row, "vat_amount"))
    return amount if doc.get("amount_includes_vat") else amount + vat


def _to_base(doc, value) -> Decimal:
    return to_base(value, doc.currency, doc.exchange_rate, doc.exchange_multiplicity, _accounting_currency())


def _revenue_bases(doc) -> dict:
    """{row number: amount with VAT in the accounting currency} of the rows of ВН-1 and ВН-К1 (А3, T-2823): the rounding
    difference of the document goes to the largest row; the part offset against an advance of a foreign-currency contract
    is at the rate of the advance (НП(С)БО 21 п. 8), the rest at the rate of the document."""
    from beeone_app.ledger.postings import common

    parts = [
        (number, _row_total(doc, row))
        for number, row in enumerate(doc.get("inventory") or [], start=1)
        if _field(row, "item") and _row_total(doc, row) > 0
    ]
    return common.allocate(doc, "ВН-1", parts, register="Customer Settlements")


def _vat_bases(doc, parts: list[tuple], key: str = "ВН-3") -> dict:
    """{(row number, account): VAT in the accounting currency} of ВН-3: the rounding difference of the document goes to
    the largest part (А3, T-2823)."""
    from beeone_app.ledger.postings import common

    return common.allocate(doc, key, parts)


def _settlements_side(doc, foreign) -> tuple[str, dict]:
    account = account_for("settlements", doc.organization, contract=doc.contract, currency=bool(foreign)).account
    subconto = build(
        account,
        counterparty=doc.counterparty,
        contract=doc.contract,
        settlement_document=(doc.doctype, doc.name),
    )
    return account, subconto


# ---------------------------------------------------------------- ВН-1: Revenue


@rule("ВН-1", DOCTYPE, source="table:inventory", when=_own_row)
def rule_vn_1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    item = _field(row, "item")
    total = _row_total(doc, row)
    if not item or total <= 0:
        return []

    foreign = _foreign_currency(doc.contract)
    account_dr, subconto_dr = _settlements_side(doc, foreign)
    account_cr = account_for("revenue", doc.organization, obj=item).account
    subconto_cr = build(account_cr, item_category=_item_category(item))

    entry = {
        "dr": account_dr,
        "dr_subconto": subconto_dr,
        "cr": account_cr,
        "cr_subconto": subconto_cr,
        "amount": _revenue_bases(doc).get(_number(doc, row), _to_base(doc, total)),
        "content": "Дохід від реалізації",
    }
    if foreign:
        entry["currency_dr"] = foreign
        entry["currency_amount_dr"] = total
    return [entry]


# ---------------------------------------------------------------- ВН-2: Advance offset


def _when_vn_2(ctx: PostingContext) -> bool:
    row = ctx.row
    if not row or not _is_sale(ctx.doc):
        return False
    settlement_type = str(_field(row, "settlement_type") or "").strip().lower()
    direction = _field(row, "direction")
    return settlement_type in ("advance", "аванс") and (not direction or direction == "expense")


@rule("ВН-2", DOCTYPE, source="register:Customer Settlements", when=_when_vn_2)
def rule_vn_2(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    # the movement keeps the offset in the accounting currency at the rate of the advance (А3, А4)
    amount = abs(_d(_field(row, "amount")))
    if amount <= 0:
        return []

    contract = _field(row, "contract") or doc.contract
    counterparty = _field(row, "counterparty") or doc.counterparty
    foreign = _foreign_currency(contract)

    account_dr = account_for("advances", doc.organization, contract=contract, currency=bool(foreign)).account
    advance_document = None
    if _field(row, "settlement_document_type") and _field(row, "settlement_document"):
        advance_document = (_field(row, "settlement_document_type"), _field(row, "settlement_document"))
    subconto_dr = build(
        account_dr,
        counterparty=counterparty,
        contract=contract,
        settlement_document=advance_document,
    )
    account_cr, subconto_cr = _settlements_side(doc, foreign)
    if account_dr == account_cr:
        return []  # аванси на рахунку розрахунків (як у 1С УТП): залік не проводиться

    entry = {
        "dr": account_dr,
        "dr_subconto": subconto_dr,
        "cr": account_cr,
        "cr_subconto": subconto_cr,
        "amount": amount,
        "content": "Залік авансу покупця",
    }
    if foreign:
        amount_currency = abs(_d(_field(row, "amount_currency")))
        entry["currency_dr"] = foreign
        entry["currency_amount_dr"] = amount_currency
        entry["currency_cr"] = foreign
        entry["currency_amount_cr"] = amount_currency
    return [entry]


# ---------------------------------------------------------------- ВН-3: VAT on income


def _when_vn_3(ctx: PostingContext) -> bool:
    if not _own_row(ctx):
        return False
    if not _taxable(ctx.doc):
        return False
    return is_vat_payer(ctx.doc.organization, ctx.doc.posting_date) and _d(_field(ctx.row, "vat_amount")) != 0


def _taxable(doc) -> bool:
    """`vat_taxation` «Оподатковується» (as АВР-3, ПП-3): no VAT for «Не оподатковується» and «Експорт»."""
    return doc.get("vat_taxation") not in ("not_taxable", "export")


@rule("ВН-3", DOCTYPE, source="table:inventory", when=_when_vn_3)
def rule_vn_3(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    item = _field(row, "item")
    vat_amount = _d(_field(row, "vat_amount"))
    if not item or vat_amount == 0:
        return []

    account_dr = account_for("revenue", doc.organization, obj=item).account
    subconto_dr = build(account_dr, item_category=_item_category(item))
    # як у 1С (T-2717, vat/first_event_1c.py): ПДВ першої події — Кт 6432 «непідтверджені», ПДВ, покритий
    # передоплатою (її першою подією), — Кт 6431
    from beeone_app.vat import first_event_1c as fe

    rows = [r for r in doc.get("inventory") or [] if _d(_field(r, "vat_amount")) != 0]
    split = fe.row_parts(doc, rows)
    first, rest = split.get(int(_field(row, "idx") or 0), (vat_amount, Decimal(0)))
    accounts = (fe.account("6432", VAT_LIABILITY), fe.account("6431", VAT_LIABILITY))
    parts = []
    for other in rows:
        if not _field(other, "item") or not _own_row_of(ctx.doc, other):
            continue
        other_vat = _d(_field(other, "vat_amount"))
        pair = split.get(int(_field(other, "idx") or 0), (other_vat, Decimal(0)))
        parts += [((int(_field(other, "idx") or 0), code), value) for code, value in zip(accounts, pair)]
    bases = _vat_bases(doc, parts)
    out = []
    for code, amount in zip(accounts, (first, rest)):
        if not amount:
            continue
        out.append({
            "dr": account_dr,
            "dr_subconto": subconto_dr,
            "cr": code,
            "cr_subconto": build(code, counterparty=doc.counterparty, settlement_document=(doc.doctype, doc.name)),
            "amount": bases.get((int(_field(row, "idx") or 0), code), _to_base(doc, amount)),
            "content": "ПДВ з доходу",
        })
    return out


# ---------------------------------------------------------------- ВН-К1: consignor goods


@rule("ВН-К1", DOCTYPE, source="table:inventory", when=_consigned_row)
def rule_vn_k1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    total = _row_total(doc, row)
    if not _field(row, "item") or total <= 0:
        return []

    foreign = _foreign_currency(doc.contract)
    account_dr, subconto_dr = _settlements_side(doc, foreign)

    consignor_contract = _field(row, "consignor_contract")
    consignor = (
        frappe.db.get_value("Counterparty Contract", consignor_contract, "counterparty") if consignor_contract else None
    )
    subconto_cr = build(COMMISSION_PAYABLE, counterparty=consignor, contract=consignor_contract)

    entry = {
        "dr": account_dr,
        "dr_subconto": subconto_dr,
        "cr": COMMISSION_PAYABLE,
        "cr_subconto": subconto_cr,
        "amount": _revenue_bases(doc).get(_number(doc, row), _to_base(doc, total)),
        "content": "Виручка комітента від продажу",
    }
    if foreign:
        entry["currency_dr"] = foreign
        entry["currency_amount_dr"] = total
    return [entry]


def _when_vn_k2(ctx: PostingContext) -> bool:
    if not _consigned_row(ctx) or not _taxable(ctx.doc):
        return False
    if not is_vat_payer(ctx.doc.organization, ctx.doc.posting_date) or _d(_field(ctx.row, "vat_amount")) == 0:
        return False
    from beeone_app.ledger.postings.vat import from_1c

    return not from_1c(ctx.doc)


@rule("ВН-К2", DOCTYPE, source="table:inventory", when=_when_vn_k2)
def rule_vn_k2(ctx: PostingContext) -> list[dict]:
    """ПДВ з продажу товарів комітента (T-3027, ПКУ ст. 189.4, 187.1): the commission agent is a VAT payer, so he charges the
    VAT on the whole value of the sale (the tax invoice to the buyer is for the whole amount). The VAT is the budget's, not
    the consignor's: Дт 685 (К = комітент; Д) Кт 643 (К = покупець; ДР = ця накладна), first event as ВН-3 (6432 / 6431).
    The credit by the consignor's tax invoice (Дт 644 Кт 685) is ЗКт-3 of the report to the consignor."""
    from beeone_app.vat import first_event_1c as fe

    doc, row = ctx.doc, ctx.row
    vat_amount = _d(_field(row, "vat_amount"))
    consignor_contract = _field(row, "consignor_contract")
    consignor = (
        frappe.db.get_value("Counterparty Contract", consignor_contract, "counterparty") if consignor_contract else None
    )
    subconto_dr = build(COMMISSION_PAYABLE, counterparty=consignor, contract=consignor_contract)
    rows = [r for r in doc.get("inventory") or [] if _d(_field(r, "vat_amount")) != 0]
    split = fe.row_parts(doc, rows)
    idx = int(_field(row, "idx") or 0)
    first, rest = split.get(idx, (vat_amount, Decimal(0)))
    accounts = (fe.account("6432", VAT_LIABILITY), fe.account("6431", VAT_LIABILITY))
    parts = []
    for other in rows:
        if not _field(other, "item") or not _consigned_row_of(doc, other):
            continue
        other_vat = _d(_field(other, "vat_amount"))
        pair = split.get(int(_field(other, "idx") or 0), (other_vat, Decimal(0)))
        parts += [((int(_field(other, "idx") or 0), code), value) for code, value in zip(accounts, pair)]
    bases = _vat_bases(doc, parts, "ВН-К2")
    out = []
    for code, amount in zip(accounts, (first, rest)):
        if not amount:
            continue
        out.append({
            "dr": COMMISSION_PAYABLE,
            "dr_subconto": subconto_dr,
            "cr": code,
            "cr_subconto": build(code, counterparty=doc.counterparty, settlement_document=(doc.doctype, doc.name)),
            "amount": bases.get((idx, code), _to_base(doc, amount)),
            "content": "ПДВ з продажу товарів комітента",
        })
    return out


# ---------------------------------------------------------------- ВН-9, ВН-10: the minimum base (T-2821)


def _row_costs(doc, row, number: int) -> dict:
    """{item: cost} of the stock expense of the row (a set gives its components): the ledger batches with the policy
    «Собівартість у бухобліку — партіями при проведенні» (as ВН-4Б), else the register «Запаси» (as ВН-4)."""
    from beeone_app.ledger.postings import sales_shipment_cost as cost

    item = _field(row, "item")
    if cost.ledger_cost_on_posting(doc):
        account = account_for("stock", doc.organization, obj=item, warehouse=doc.get("warehouse")).account
        value = cost._batch_costs(doc, account).get(int(_field(row, "idx") or number), Decimal(0))
        return {item: value} if value else {}
    flags = getattr(doc, "flags", None)
    if flags is None:
        flags = frappe._dict()
    movements = flags.get("t2821_stock_rows")
    if movements is None:
        from beeone_app.ledger.postings.engine import _source_rows

        # T-3021: the packaging movements (table «Тара») are not goods of the row: their credit is ТР-2
        movements = [m for m in _source_rows(doc, "register:Stock")
                     if _d(_field(m, "qty")) < 0 and not cost.packaging_expense(doc, m)]
        flags.t2821_stock_rows = movements
    out = {}
    for movement in movements:
        if int(_field(movement, "line_no") or 0) == number:
            key = _field(movement, "item")
            out[key] = out.get(key, Decimal(0)) + abs(_d(_field(movement, "amount"))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return out


def _min_base_rows(ctx: PostingContext) -> bool:
    if not _own_row(ctx) or not _field(ctx.row, "item") or not _taxable(ctx.doc):
        return False
    if not is_vat_payer(ctx.doc.organization, ctx.doc.posting_date):
        return False
    from beeone_app.ledger.postings.vat import from_1c

    return not from_1c(ctx.doc)


def _number(doc, row) -> int:
    for number, other in enumerate(doc.get("inventory") or [], start=1):
        if other is row:
            return number
    return int(_field(row, "idx") or 0)


@rule("ВН-9", DOCTYPE, source="table:inventory", when=_min_base_rows)
def rule_vn_9(ctx: PostingContext) -> list[dict]:
    from beeone_app.ledger.postings import vat

    doc, row = ctx.doc, ctx.row
    cost = sum(_row_costs(doc, row, _number(doc, row)).values(), Decimal(0))
    net = _to_base(doc, _row_total(doc, row) - _d(_field(row, "vat_amount")))
    if cost <= 0 or net >= cost:
        return []
    item = _field(row, "item")
    rate = vat.rate_of(doc, item=item, row_rate=_field(row, "vat_rate"))
    amount = vat.vat_of(cost - net, rate)
    if not amount:
        return []
    if net <= 0:
        vat.warn(doc, frappe._("Безоплатна передача {0}: ПДВ нараховано від ціни придбання {1} (ст. 188.1 ПКУ)").format(item, cost))
    else:
        vat.warn(doc, frappe._("{0} продано нижче ціни придбання ({1} < {2}): ПДВ нараховано від мінімальної бази "
                               "(ст. 188.1 ПКУ)").format(item, net, cost))
    line = vat._line(
        cost - net, rate, item=item, qty=abs(_d(_field(row, "qty"))), reason="free_supply" if net <= 0 else "below_purchase_price"
    )
    return vat.liability_on_expenses(
        doc, amount, "ПДВ з мінімальної бази (ст. 188.1 ПКУ)", department=doc.get("department"), line=line
    )


def _free_row(ctx: PostingContext) -> bool:
    if not _own_row(ctx) or not _field(ctx.row, "item") or _row_total(ctx.doc, ctx.row) != 0:
        return False
    from beeone_app.ledger.postings.vat import from_1c

    return not from_1c(ctx.doc)


@rule("ВН-10", DOCTYPE, source="table:inventory", when=_free_row)
def rule_vn_10(ctx: PostingContext) -> list[dict]:
    from beeone_app.ledger.postings import vat

    doc, row = ctx.doc, ctx.row
    dr, dr_subconto = vat.other_expenses_debit(doc, doc.get("department"))
    out = []
    for item, cost in _row_costs(doc, row, _number(doc, row)).items():
        if not cost:
            continue
        cr = account_for("cost_of_sales", doc.organization, obj=item).account
        out.append({
            "dr": dr,
            "dr_subconto": dr_subconto,
            "cr": cr,
            "cr_subconto": build(cr, item_category=_item_category(item)),
            "amount": cost,
            "content": "Собівартість безоплатно переданих запасів",
        })
    return out
