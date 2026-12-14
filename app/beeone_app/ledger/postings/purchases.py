# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules of the subsystem «закупівлі»: ПН-1…ПН-7, ДВ-1…ДВ-3, ПвП-1…ПвП-3, ЗКт-1…ЗКт-3 (T-2267).

Source of truth: docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › закупівлі»).

- Purchase Receipt: ПН-1 stock Дт / settlements Кт (net of VAT for a payer); ПН-2 expense rows (ТЧ «Витрати», not in the DocType
  yet: the rule waits for the table); ПН-3 Дт 644 Кт settlements; ПН-4 advance offset; ПН-5 off-balance 024; ПН-6 off-balance 022;
  ПН-7 fixed assets rows (ТЧ «Майно», the same).
- Landed Cost: ДВ-1 allocation rows (without VAT for a payer, with VAT for a non-payer — T-2821), ДВ-2 VAT, ДВ-3 advance
  offset.
- «ПДВ у вартість» (`vat_in_cost`, T-2821): ПН-1, ПН-2, ПН-7 take the rows with VAT and ПН-3 is not written.
- Supplier Return: ПвП-1 cost of the return; ПвП-2 is written only by the step К1 (the difference between the price of the
  return and its final cost); ПвП-3 VAT.
- Consignor Report: ЗКт-1 off-balance 024 written off, ЗКт-2 commission, ЗКт-3 VAT of the commission.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings import deferred_expense
from beeone_app.ledger.postings.subconto import build
from beeone_app.ledger.resolver import account_for

RECEIPT = "Purchase Receipt"
LANDED = "Landed Cost"
RETURN = "Supplier Return"
CONSIGNOR = "Consignor Report"
OFF_BALANCE_COMMISSION = "024"
OFF_BALANCE_PROCESSING = "022"
SUPPLIER_SETTLEMENTS = "Supplier Settlements"


# ---------------------------------------------------------------- common


def _qty(row) -> float:
    return float(c.d(c.field(row, "qty")) * (c.d(c.field(row, "conversion_factor")) or Decimal(1)))


def _net(row) -> Decimal:
    """Row amount without VAT: the total less VAT (the settlements side carries the VAT in the ПН-3 entry)."""
    total = c.d(c.field(row, "total")) or c.d(c.field(row, "amount")) + c.d(c.field(row, "vat_amount"))
    return total - c.d(c.field(row, "vat_amount"))


def _vat_in_cost(doc) -> bool:
    """«ПДВ у вартість» (T-2821): the purchase is for the operations exempt / not taxable by VAT (ПКУ ст. 198.5), the VAT of
    the rows is a part of the cost, not a credit. A document carried over from 1С keeps its entries."""
    if not doc.get("vat_in_cost"):
        return False
    from beeone_app.ledger.postings.vat import from_1c

    return not from_1c(doc)


def _row_amount(ctx: PostingContext, row) -> Decimal:
    """The amount of a debit row: without VAT for a payer, with VAT for a non-payer or a purchase with the VAT in the cost (А7)."""
    total = c.d(c.field(row, "total")) or c.d(c.field(row, "amount")) + c.d(c.field(row, "vat_amount"))
    return _net(row) if c.payer(ctx.doc) and not _vat_in_cost(ctx.doc) else total


def _settlements_credit(ctx: PostingContext, amount_doc: Decimal, entry: dict, content: str, *, document=None, part=None) -> dict:
    """Add the settlements credit (К; Д; ДР) to the entry, with the foreign amount for a foreign-currency contract.
    ``part`` is the key of the amount in ``_receipt_bases`` (a Purchase Receipt)."""
    doc = ctx.doc
    account, subconto, currency = c.settlements(doc, doc.contract, doc.counterparty, document)
    amount = c.base(doc, amount_doc)
    if part is not None:
        amount = _receipt_bases(ctx).get(part, amount)
    entry.update(cr=account, cr_subconto=subconto, amount=amount, content=content)
    return c.add_currency(entry, "cr", currency, amount_doc)


def _position(doc, table: str, row) -> int:
    for number, other in enumerate(doc.get(table) or [], start=1):
        if other is row:
            return number
    return int(c.field(row, "idx") or 0)


def _receipt_bases(ctx: PostingContext) -> dict:
    """{part: amount in the accounting currency} of the settlements credits of a Purchase Receipt — the rows of ПН-1, ПН-2,
    ПН-7 and the VAT of ПН-3 (А3, T-2823): the rounding difference of the document goes to the largest part; the part
    offset against an advance to the supplier under a foreign-currency contract is at the rate of the advance (НП(С)БО 21
    п. 8), the rest at the rate of the document."""
    doc = ctx.doc
    parts = []
    for number, row in enumerate(doc.get("inventory") or [], start=1):
        if c.is_stock_item(c.field(row, "item")):
            parts.append((("inventory", number), _row_amount(ctx, row)))
    for table in ("expenses", "assets"):
        for number, row in enumerate(doc.get(table) or [], start=1):
            parts.append(((table, number), _row_amount(ctx, row)))
    if _when_vat(ctx):
        vat = _vat_total(doc)
        parts += [(("vat", code), amount) for code, amount in _vat_parts(doc, vat)]
    parts = [(key, amount) for key, amount in parts if amount > 0]
    return c.allocate(doc, "ПН", parts, register=SUPPLIER_SETTLEMENTS)


def _settlements_debit(ctx: PostingContext, amount_doc: Decimal, entry: dict, content: str, *, document=None) -> dict:
    doc = ctx.doc
    account, subconto, currency = c.settlements(doc, doc.contract, doc.counterparty, document)
    entry.update(dr=account, dr_subconto=subconto, amount=c.base(doc, amount_doc), content=content)
    return c.add_currency(entry, "dr", currency, amount_doc)


def _vat_total(doc) -> Decimal:
    """VAT of all the rows of the document (inventory, expenses, assets)."""
    total = Decimal(0)
    for table in ("inventory", "expenses", "assets"):
        total += sum((c.d(c.field(row, "vat_amount")) for row in doc.get(table) or []), Decimal(0))
    return total or c.d(doc.get("vat_amount"))


def _advance_offset(ctx: PostingContext, content: str) -> list[dict]:
    """Дт РО(розрахунки, Д) (ДР = цей документ) Кт РО(аванси, Д) (ДР авансу): the offset movement of the register."""
    doc, row = ctx.doc, ctx.row
    amount = abs(c.d(c.field(row, "amount")))
    settlement_type = str(c.field(row, "settlement_type") or "").strip().lower()
    direction = c.field(row, "direction")
    if amount <= 0 or settlement_type not in ("advance", "аванс") or (direction and direction != "expense"):
        return []
    contract = c.field(row, "contract") or doc.contract
    counterparty = c.field(row, "counterparty") or doc.counterparty
    currency = c.foreign_contract_currency(contract)
    dr, dr_subconto, _ = c.settlements(doc, contract, counterparty)
    advance_doc = None
    if c.field(row, "settlement_document_type") and c.field(row, "settlement_document"):
        advance_doc = (c.field(row, "settlement_document_type"), c.field(row, "settlement_document"))
    cr = account_for("advances", doc.organization, contract=contract, currency=bool(currency)).account
    if cr == dr:
        return []  # аванси на рахунку розрахунків (як у 1С УТП): залік не проводиться
    cr_subconto = build(cr, counterparty=counterparty, contract=contract, settlement_document=advance_doc)
    entry = {"dr": dr, "dr_subconto": dr_subconto, "cr": cr, "cr_subconto": cr_subconto, "amount": amount, "content": content}
    if currency:
        foreign = abs(c.d(c.field(row, "amount_currency")))
        entry.update(currency_dr=currency, currency_amount_dr=foreign, currency_cr=currency, currency_amount_cr=foreign)
    return [entry]


def _is_advance_offset(ctx: PostingContext) -> bool:
    row = ctx.row
    settlement_type = str(c.field(row, "settlement_type") or "").strip().lower()
    direction = c.field(row, "direction")
    return bool(row) and settlement_type in ("advance", "аванс") and (not direction or direction == "expense")


# ---------------------------------------------------------------- Purchase Receipt


def _supplier(ctx: PostingContext) -> bool:
    return c.kind(ctx.doc) in (None, "", "from_supplier")


def _when_pn_1(ctx: PostingContext) -> bool:
    return _supplier(ctx) and bool(ctx.row) and c.is_stock_item(c.field(ctx.row, "item"))


@rule("ПН-1", RECEIPT, source="table:inventory", when=_when_pn_1)
def rule_pn_1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    item, warehouse = c.field(row, "item"), doc.get("warehouse")
    amount = _row_amount(ctx, row)
    if amount <= 0:
        return []
    dr = account_for("stock", doc.organization, obj=item, warehouse=warehouse).account
    entry = {"dr": dr, "dr_subconto": build(dr, item=item, warehouse=warehouse), "qty_dr": _qty(row)}
    return [_settlements_credit(ctx, amount, entry, "Надходження запасів", part=("inventory", _position(doc, "inventory", row)))]


@rule("ПН-2", RECEIPT, source="table:expenses", when=lambda ctx: _supplier(ctx) and bool(ctx.row))
def rule_pn_2(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    amount = _row_amount(ctx, row)
    if amount <= 0:
        return []
    item = c.field(row, "income_expense_item")
    department = c.field(row, "department") or doc.get("department")
    deferred = deferred_expense.receipt_debit(doc, row, amount)
    if deferred:
        dr, dr_subconto = deferred
    else:
        dr = c.expense_account(doc, item, row)
        dr_subconto = c.lenient(dr, income_expense_item=item, department=department)
    entry = {"dr": dr, "dr_subconto": dr_subconto}
    return [_settlements_credit(ctx, amount, entry, "Послуги постачальника", part=("expenses", _position(doc, "expenses", row)))]


def _when_vat(ctx: PostingContext) -> bool:
    return _supplier(ctx) and c.payer(ctx.doc) and _vat_total(ctx.doc) != 0 and not _vat_in_cost(ctx.doc)


def _vat_parts(doc, vat) -> list[tuple]:
    """Як у 1С (T-2717, vat/first_event_1c.py): [(account, VAT)] — ПДВ першої події на 6442 «непідтверджений», ПДВ, покритий
    попередньою оплатою (її першою подією), — на 6441."""
    from beeone_app.vat import first_event_1c as fe

    first = min(fe.event_first_vat(doc, vat), vat)
    return [(fe.account("6442", c.VAT_CREDIT), first), (fe.account("6441", c.VAT_CREDIT), vat - first)]


def _vat_credit_entries(ctx: PostingContext, vat, content: str) -> list[dict]:
    """Дт 6442 / 6441 Кт РО(розрахунки, Д) by ``_vat_parts``; a Purchase Receipt takes the amounts of ``_receipt_bases``."""
    doc = ctx.doc
    out = []
    for code, amount in _vat_parts(doc, vat):
        if amount:
            entry = {"dr": code, "dr_subconto": c.lenient(code, counterparty=doc.counterparty, settlement_document=(doc.doctype, doc.name))}
            part = ("vat", code) if doc.doctype == RECEIPT else None
            out.append(_settlements_credit(ctx, amount, entry, content, part=part))
    return out


@rule("ПН-3", RECEIPT, when=_when_vat)
def rule_pn_3(ctx: PostingContext) -> list[dict]:
    return _vat_credit_entries(ctx, _vat_total(ctx.doc), "ПДВ, що підлягає кредиту")


@rule("ПН-4", RECEIPT, source="register:Supplier Settlements", when=lambda ctx: _supplier(ctx) and _is_advance_offset(ctx))
def rule_pn_4(ctx: PostingContext) -> list[dict]:
    return _advance_offset(ctx, "Залік авансу постачальнику")


@rule("ПН-5", RECEIPT, source="table:inventory", when=lambda ctx: c.kind(ctx.doc) == "commission_receipt" and bool(ctx.row))
def rule_pn_5(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    item = c.field(row, "item")
    amount = c.base(doc, c.d(c.field(row, "total")) or c.d(c.field(row, "amount")))
    if not item or amount <= 0:
        return []
    return [
        {
            "dr": OFF_BALANCE_COMMISSION,
            "dr_subconto": build(OFF_BALANCE_COMMISSION, item=item, counterparty=doc.counterparty),
            "amount": amount,
            "qty_dr": _qty(row),
            "content": "Прийнято на комісію",
        }
    ]


@rule("ПН-6", RECEIPT, source="table:inventory", when=lambda ctx: c.kind(ctx.doc) == "processing_receipt" and bool(ctx.row))
def rule_pn_6(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    item = c.field(row, "item")
    amount = c.base(doc, c.d(c.field(row, "total")) or c.d(c.field(row, "amount")))
    if not item or amount <= 0:
        return []
    return [
        {
            "dr": OFF_BALANCE_PROCESSING,
            "dr_subconto": build(OFF_BALANCE_PROCESSING, item=item, counterparty=doc.counterparty),
            "amount": amount,
            "qty_dr": _qty(row),
            "content": "Прийнято в переробку",
        }
    ]


# asset group -> account of capital investments (docs/майно/перерахування.md)
INVESTMENT_ACCOUNTS = {
    "land": "152",
    "buildings": "152",
    "machinery": "152",
    "vehicles": "152",
    "tools_furniture": "152",
    "other_fixed": "152",
    "low_value": "153",
    "intangible": "154",
    # T-2828
    "land_improvements": "152",
    "animals": "152",
    "perennials": "152",
    "library": "153",
    "temporary_structures": "153",
    "natural_resources_tangible": "153",
    "returnable_containers": "153",
    "rental_items": "153",
    "other_tangible": "153",
}


def investment_account(asset) -> str:
    group = frappe.db.get_value("Fixed Asset", asset, "asset_group") if asset else None
    return INVESTMENT_ACCOUNTS.get(group or "machinery", "152")


@rule("ПН-7", RECEIPT, source="table:assets", when=lambda ctx: _supplier(ctx) and bool(ctx.row))
def rule_pn_7(ctx: PostingContext) -> list[dict]:
    row = ctx.row
    amount = _row_amount(ctx, row)
    asset = c.field(row, "asset")
    if amount <= 0:
        return []
    dr = investment_account(asset)
    entry = {"dr": dr, "dr_subconto": build(dr, fixed_asset=asset)}
    return [_settlements_credit(ctx, amount, entry, "Придбання необоротного активу", part=("assets", _position(ctx.doc, "assets", row)))]


# ---------------------------------------------------------------- Landed Cost


def _receipt_warehouse(row) -> str | None:
    receipt = c.field(row, "receipt")
    return frappe.db.get_value(RECEIPT, receipt, "warehouse") if receipt else None


def _landed_share(doc, row, allocated: Decimal) -> Decimal:
    """The amount of the allocation row in the stock (T-2821): the allocation spreads `document_amount`, which has the VAT
    in it when «ціна включає ПДВ» (docs/закупівлі/додаткові-витрати.md, А13). A payer takes the share without VAT (the VAT is
    ДВ-2), a non-payer — with VAT (there is no ДВ-2, the VAT is a part of the cost, А7). The last row takes the rounding
    difference so that the rows sum to the amount. A document carried over from 1С keeps the allocated amount."""
    vat = c.d(doc.get("vat_amount"))
    document_amount = c.d(doc.get("document_amount"))
    from beeone_app.ledger.postings.vat import from_1c

    if not vat or document_amount <= 0 or from_1c(doc):
        return allocated
    net = document_amount - (vat if doc.get("amount_includes_vat") else Decimal(0))
    wanted = net if c.payer(doc) else net + vat
    if wanted == document_amount:
        return allocated
    rows = [r for r in doc.get("allocation") or [] if c.field(r, "item") and c.d(c.field(r, "allocated_amount")) > 0]
    shares = [(c.d(c.field(r, "allocated_amount")) * wanted / document_amount).quantize(c.CENT, rounding=ROUND_HALF_UP) for r in rows]
    if rows and sum((c.d(c.field(r, "allocated_amount")) for r in rows), Decimal(0)) == document_amount:
        shares[-1] += wanted - sum(shares, Decimal(0))
    for r, share in zip(rows, shares):
        if r is row or (c.field(r, "idx") and c.field(r, "idx") == c.field(row, "idx")):
            return share
    return (allocated * wanted / document_amount).quantize(c.CENT, rounding=ROUND_HALF_UP)


@rule("ДВ-1", LANDED, source="table:allocation")
def rule_dv_1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    item, amount = c.field(row, "item"), c.d(c.field(row, "allocated_amount"))
    if not item or amount <= 0:
        return []
    amount = _landed_share(doc, row, amount)
    warehouse = _receipt_warehouse(row)
    dr = account_for("stock", doc.organization, obj=item, warehouse=warehouse).account
    entry = {"dr": dr, "dr_subconto": build(dr, item=item, warehouse=warehouse)}
    return [_settlements_credit(ctx, amount, entry, "Додаткові витрати на придбання")]


@rule("ДВ-2", LANDED, when=lambda ctx: c.payer(ctx.doc) and c.d(ctx.doc.get("vat_amount")) != 0)
def rule_dv_2(ctx: PostingContext) -> list[dict]:
    return _vat_credit_entries(ctx, c.d(ctx.doc.get("vat_amount")), "ПДВ з додаткових витрат")


@rule("ДВ-3", LANDED, source="register:Supplier Settlements", when=_is_advance_offset)
def rule_dv_3(ctx: PostingContext) -> list[dict]:
    return _advance_offset(ctx, "Залік авансу постачальнику")


# ---------------------------------------------------------------- Supplier Return


def _to_supplier(ctx: PostingContext) -> bool:
    return c.kind(ctx.doc) in (None, "", "to_supplier")


def _is_expense(row) -> bool:
    return bool(row) and bool(c.field(row, "item")) and c.d(c.field(row, "qty")) < 0


def _receipt_document(doc) -> tuple[str, str]:
    base = doc.get("base_receipt")
    return (RECEIPT, base) if base else (doc.doctype, doc.name)


def _return_row(doc, movement):
    """The row of the document the stock movement belongs to (by item, variant and batch)."""
    for row in doc.get("inventory") or []:
        if c.field(row, "item") != c.field(movement, "item"):
            continue
        for name in ("item_variant", "batch"):
            if c.field(movement, name) and c.field(row, name) != c.field(movement, name):
                break
        else:
            return row
    return None


@rule("ПвП-1", RETURN, source="register:Stock", when=lambda ctx: _to_supplier(ctx) and _is_expense(ctx.row) and c.is_stock_item(c.field(ctx.row, "item")))
def rule_pvp_1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    item, warehouse = c.field(row, "item"), c.field(row, "warehouse") or doc.get("warehouse")
    cost = abs(c.d(c.field(row, "amount")))
    if cost == 0:
        return []
    cr = account_for("stock", doc.organization, obj=item, warehouse=warehouse).account
    dr, dr_subconto, currency = c.settlements(doc, doc.contract, doc.counterparty, _receipt_document(doc))
    entry = {
        "dr": dr,
        "dr_subconto": dr_subconto,
        "cr": cr,
        "cr_subconto": build(cr, item=item, warehouse=warehouse),
        "amount": cost.quantize(c.CENT, rounding=ROUND_HALF_UP),
        "qty_cr": float(abs(c.d(c.field(row, "qty")))),
        "content": "Повернення постачальнику",
    }
    return [entry]


def _when_pvp_2(ctx: PostingContext) -> bool:
    # written only by the step К1 of the period closing, which passes the final cost
    return "final_cost" in (ctx.extra or {}) and _to_supplier(ctx) and _is_expense(ctx.row)


@rule("ПвП-2", RETURN, source="register:Stock", when=_when_pvp_2)
def rule_pvp_2(ctx: PostingContext) -> list[dict]:
    doc, movement = ctx.doc, ctx.row
    source = _return_row(doc, movement)
    if source is None:
        return []
    row_qty = c.d(c.field(source, "qty")) * (c.d(c.field(source, "conversion_factor")) or Decimal(1))
    share = (abs(c.d(c.field(movement, "qty"))) / row_qty) if row_qty else Decimal(1)
    price = c.base(doc, _net(source) * share)
    difference = (price - c.d(ctx.extra["final_cost"])).quantize(c.CENT, rounding=ROUND_HALF_UP)
    if difference == 0:
        return []
    account, subconto, currency = c.settlements(doc, doc.contract, doc.counterparty, (doc.doctype, doc.name))
    if difference > 0:
        income = c.predefined_item("other_income")
        entry = {
            "dr": account,
            "dr_subconto": subconto,
            "cr": "719",
            "cr_subconto": c.lenient("719", income_expense_item=income),
        }
    else:
        expense = c.predefined_item("other_expenses")
        entry = {
            "dr": "949",
            "dr_subconto": c.lenient("949", income_expense_item=expense, department=doc.get("department")),
            "cr": account,
            "cr_subconto": subconto,
        }
    entry.update(amount=abs(difference), content="Різниця вартості повернення")
    return [entry]


@rule("ПвП-3", RETURN, source="table:inventory", when=lambda ctx: _to_supplier(ctx) and c.payer(ctx.doc) and bool(ctx.row) and c.d(c.field(ctx.row, "vat_amount")) != 0)
def rule_pvp_3(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    document = _receipt_document(doc)
    vat = c.d(c.field(row, "vat_amount"))
    account, subconto, currency = c.settlements(doc, doc.contract, doc.counterparty, document)
    entry = {
        "dr": account,
        "dr_subconto": subconto,
        "cr": c.VAT_CREDIT,
        "cr_subconto": build(c.VAT_CREDIT, counterparty=doc.counterparty, settlement_document=document),
        "amount": c.base(doc, vat),
        "content": "ПДВ при поверненні",
    }
    return [c.add_currency(entry, "dr", currency, vat)]


# ---------------------------------------------------------------- Consignor Report


def _consignor_row(ctx: PostingContext) -> bool:
    return bool(ctx.row) and bool(c.field(ctx.row, "item"))


@rule("ЗКт-1", CONSIGNOR, source="table:inventory", when=_consignor_row)
def rule_zkt_1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    amount = c.base(doc, c.d(c.field(row, "total")) or c.d(c.field(row, "amount")))
    if amount <= 0:
        return []
    return [
        {
            "cr": OFF_BALANCE_COMMISSION,
            "cr_subconto": build(OFF_BALANCE_COMMISSION, item=c.field(row, "item"), counterparty=doc.counterparty),
            "amount": amount,
            "qty_cr": _qty(row),
            "content": "Списано продані товари комітента",
        }
    ]


def _commission_with_vat(doc) -> Decimal:
    commission = c.d(doc.get("commission_amount"))
    return commission + (_commission_vat(doc) if c.payer(doc) else Decimal(0))


def _commission_vat(doc) -> Decimal:
    """VAT of the commission: the header VAT of the report (the commission is the only service of the document)."""
    return c.d(doc.get("vat_amount"))


@rule("ЗКт-2", CONSIGNOR, when=lambda ctx: c.d(ctx.doc.get("commission_amount")) > 0)
def rule_zkt_2(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    amount = c.base(doc, _commission_with_vat(doc))
    return [
        {
            "dr": "685",
            "dr_subconto": build("685", counterparty=doc.counterparty, contract=doc.contract),
            "cr": "703",
            "cr_subconto": build("703"),
            "amount": amount,
            "content": "Комісійна винагорода",
        }
    ]


@rule("ЗКт-3", CONSIGNOR, when=lambda ctx: c.payer(ctx.doc) and _commission_vat(ctx.doc) != 0)
def rule_zkt_3(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    return [
        {
            "dr": "703",
            "dr_subconto": build("703"),
            "cr": c.VAT_LIABILITY,
            "cr_subconto": build(c.VAT_LIABILITY, counterparty=doc.counterparty, settlement_document=(doc.doctype, doc.name)),
            "amount": c.base(doc, _commission_vat(doc)),
            "content": "ПДВ з винагороди",
        }
    ]
