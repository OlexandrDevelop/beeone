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
- Supplier Return: ПвП-1 cost of the return; ПвП-2 the difference between the price of the return and its cost, written on
  the posting, К1 posts its change (T-3027); ПвП-3 VAT (not for a payer's purchase «ПДВ у вартість», a non-payer).
- Consignor Report (T-3027, ПКУ ст. 189.4): ЗКт-1 off-balance 024 written off at the acceptance price, ЗКт-2 commission (less the VAT
  inside it), ЗКт-3 VAT credit by the tax invoice of the consignor.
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


def _receipt_vat_in_cost(receipt) -> bool:
    return bool(receipt) and bool(frappe.db.get_value(RECEIPT, receipt, "vat_in_cost"))


def _vat_in_cost(doc) -> bool:
    """«ПДВ у вартість» (T-2821): the purchase is for the operations exempt / not taxable by VAT (ПКУ ст. 198.5), the VAT of
    the rows is a part of the cost, not a credit. A document carried over from 1С keeps its entries.
    A Supplier Return (T-3027) follows the receipt it returns (`base_receipt`): the VAT of that purchase was not a credit,
    so the return does not reverse it (ПКУ ст. 198.5, 192.1)."""
    flag = doc.get("vat_in_cost")
    if flag is None and doc.doctype == RETURN:
        flag = _receipt_vat_in_cost(doc.get("base_receipt"))
    if not flag:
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


def _landed_row_in_cost(doc, row) -> bool:
    """The row of the allocation is for a receipt «ПДВ у вартість»: the VAT of the expense is a part of its cost (T-3027,
    ПКУ ст. 198.5), a payer takes no credit. A non-payer has the VAT in the cost always."""
    if not c.payer(doc):
        return True
    from beeone_app.ledger.postings.vat import from_1c

    return _receipt_vat_in_cost(c.field(row, "receipt")) and not from_1c(doc)


def _landed_rows(doc) -> list:
    return [r for r in doc.get("allocation") or [] if c.field(r, "item") and c.d(c.field(r, "allocated_amount")) > 0]


def _landed_share(doc, row, allocated: Decimal) -> Decimal:
    """The amount of the allocation row in the stock (T-2821, T-3027): the allocation spreads `document_amount`, which has the
    VAT in it when «ціна включає ПДВ» (docs/закупівлі/додаткові-витрати.md, А13). A row of a receipt with the VAT in the cost
    (a non-payer, or «ПДВ у вартість») takes its share with VAT (the VAT is not a credit, А7), the other rows of a payer
    take the share without VAT (the VAT is ДВ-2). The last row takes the rounding difference so that the rows sum to the
    amount. A document carried over from 1С keeps the allocated amount."""
    vat = c.d(doc.get("vat_amount"))
    document_amount = c.d(doc.get("document_amount"))
    from beeone_app.ledger.postings.vat import from_1c

    if not vat or document_amount <= 0 or from_1c(doc):
        return allocated
    net = document_amount - (vat if doc.get("amount_includes_vat") else Decimal(0))
    rows = _landed_rows(doc)

    def wanted(r) -> Decimal:
        return net + (vat if _landed_row_in_cost(doc, r) else Decimal(0))

    if all(wanted(r) == document_amount for r in rows) and wanted(row) == document_amount:
        return allocated
    shares = [(c.d(c.field(r, "allocated_amount")) * wanted(r) / document_amount).quantize(c.CENT, rounding=ROUND_HALF_UP) for r in rows]
    if rows and sum((c.d(c.field(r, "allocated_amount")) for r in rows), Decimal(0)) == document_amount:
        exact = sum((c.d(c.field(r, "allocated_amount")) * wanted(r) / document_amount for r in rows), Decimal(0))
        shares[-1] += exact.quantize(c.CENT, rounding=ROUND_HALF_UP) - sum(shares, Decimal(0))
    for r, share in zip(rows, shares):
        if r is row or (c.field(r, "idx") and c.field(r, "idx") == c.field(row, "idx")):
            return share
    return (allocated * wanted(row) / document_amount).quantize(c.CENT, rounding=ROUND_HALF_UP)


def _landed_credit_vat(doc) -> Decimal:
    """The VAT of the expense that is a credit (ДВ-2): the part of the allocation of the rows without «ПДВ у вартість»
    (T-3027); the VAT of the other rows is in their cost (ДВ-1)."""
    vat = c.d(doc.get("vat_amount"))
    rows = _landed_rows(doc)
    total = sum((c.d(c.field(r, "allocated_amount")) for r in rows), Decimal(0))
    if not vat or total <= 0:
        return vat
    credit = sum((c.d(c.field(r, "allocated_amount")) for r in rows if not _landed_row_in_cost(doc, r)), Decimal(0))
    if credit == total:
        return vat
    document_amount = c.d(doc.get("document_amount"))
    if total == document_amount > 0:
        # ДВ-1 of the rows sums to round(net + VAT in the cost) (`_landed_share`): the credit is what is left of the VAT, so
        # that ДВ-1 + ДВ-2 equal the document total to the kopeck
        net = document_amount - (vat if doc.get("amount_includes_vat") else Decimal(0))
        in_cost = (vat * (total - credit) / total + net).quantize(c.CENT, rounding=ROUND_HALF_UP)
        return vat - (in_cost - net)
    return (vat * credit / total).quantize(c.CENT, rounding=ROUND_HALF_UP)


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
    vat = _landed_credit_vat(ctx.doc)
    return _vat_credit_entries(ctx, vat, "ПДВ з додаткових витрат") if vat else []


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
    """The row of the document the stock movement belongs to: by the line number (the stock writes one movement per row),
    else by item, variant and batch."""
    line_no = c.field(movement, "line_no")
    rows = doc.get("inventory") or []
    if line_no:
        for number, row in enumerate(rows, start=1):
            if number == int(line_no) and c.field(row, "item") == c.field(movement, "item"):
                return row
    for row in doc.get("inventory") or []:
        if c.field(row, "item") != c.field(movement, "item"):
            continue
        for name in ("item_variant", "batch"):
            if c.field(movement, name) and c.field(row, name) != c.field(movement, name):
                break
        else:
            return row
    return None


def _return_price(ctx: PostingContext, movement) -> Decimal | None:
    """The price of the return of the movement in the document currency: the part of the row (by quantity) without VAT for a
    payer, with VAT for a non-payer or a purchase with the VAT in the cost (as ПН-1, `_row_amount`); None without the row."""
    doc = ctx.doc
    source = _return_row(doc, movement)
    if source is None:
        return None
    row_qty = c.d(c.field(source, "qty")) * (c.d(c.field(source, "conversion_factor")) or Decimal(1))
    share = (abs(c.d(c.field(movement, "qty"))) / row_qty) if row_qty else Decimal(1)
    return _row_amount(ctx, source) * share


def _step_k1(ctx: PostingContext) -> bool:
    return "final_cost" in (ctx.extra or {})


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
    if not _step_k1(ctx):
        # the foreign balance of 631 falls by the price of the return (НП(С)БО 21 п. 8); the difference with the cost, ПвП-2,
        # has no foreign amount. К1 adjusts the cost in the accounting currency only.
        price = _return_price(ctx, row)
        if price:
            c.add_currency(entry, "dr", currency, price)
    return [entry]


def _difference_entries(doc, old: Decimal, new: Decimal) -> list[dict]:
    """ПвП-2 for the difference (price − cost): an income (+, Дт 631 Кт 719) or an expense (−, Дт 949 Кт 631). ``old`` is the
    difference already posted (0 on the posting of the document); К1 posts the change: the old difference is stornoed
    (a negative amount) and the new one is written, entries of one side are joined."""
    account, subconto, _currency = c.settlements(doc, doc.contract, doc.counterparty, _receipt_document(doc))

    def pair(sign: int) -> dict:
        if sign > 0:
            return {
                "dr": account,
                "dr_subconto": subconto,
                "cr": "719",
                "cr_subconto": c.lenient("719", income_expense_item=c.predefined_item("other_income")),
            }
        return {
            "dr": "949",
            "dr_subconto": c.lenient("949", income_expense_item=c.predefined_item("other_expenses"), department=doc.get("department")),
            "cr": account,
            "cr_subconto": subconto,
        }

    sign_old, sign_new = (old > 0) - (old < 0), (new > 0) - (new < 0)
    parts = []
    if sign_old == sign_new or not sign_old or not sign_new:
        sign = sign_new or sign_old
        if sign and new * sign - old * sign:
            # the amount of the change in the direction of the side
            parts.append((sign, new * sign - old * sign))
    else:
        parts += [(sign_old, -abs(old)), (sign_new, abs(new))]
    out = []
    for sign, amount in parts:
        entry = pair(sign)
        entry.update(amount=amount, content="Різниця вартості повернення")
        out.append(entry)
    return out


def _when_pvp_2(ctx: PostingContext) -> bool:
    return _to_supplier(ctx) and _is_expense(ctx.row) and c.is_stock_item(c.field(ctx.row, "item"))


@rule("ПвП-2", RETURN, source="register:Stock", when=_when_pvp_2)
def rule_pvp_2(ctx: PostingContext) -> list[dict]:
    """The difference between the price of the return (the debt written off) and its cost of the stock (T-3027: written on the
    posting, so 631 equals the settlements register without К1; К1 posts the change when the cost is adjusted)."""
    doc, movement = ctx.doc, ctx.row
    price_doc = _return_price(ctx, movement)
    if price_doc is None:
        return []
    price = c.base(doc, price_doc)
    cost = abs(c.d(c.field(movement, "amount")))
    old = (price - cost).quantize(c.CENT, rounding=ROUND_HALF_UP)
    if _step_k1(ctx):
        new = (price - c.d(ctx.extra["final_cost"])).quantize(c.CENT, rounding=ROUND_HALF_UP)
        return _difference_entries(doc, old, new)
    entries = _difference_entries(doc, Decimal(0), old)
    if cost == 0 and entries and entries[0]["dr"] != "949":
        # ПвП-1 is not written for a free movement: the foreign balance falls here
        _account, _subconto, currency = c.settlements(doc, doc.contract, doc.counterparty, _receipt_document(doc))
        c.add_currency(entries[0], "dr", currency, price_doc)
    return entries


@rule("ПвП-3", RETURN, source="table:inventory", when=lambda ctx: _to_supplier(ctx) and c.payer(ctx.doc) and not _vat_in_cost(ctx.doc) and bool(ctx.row) and c.d(c.field(ctx.row, "vat_amount")) != 0)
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


@rule("ЗКт-1", CONSIGNOR, source="register:Consignment Stock")
def rule_zkt_1(ctx: PostingContext) -> list[dict]:
    """Off-balance 024 is written off at the price of the acceptance (T-3027): the movement «прийняті, продано» of the
    register «Запаси на комісії» carries the acceptance value of the quantity sold, the same value ПН-5 debited. The sale
    price is not the 024 price: 1000 accepted, 1200 sold leaves 024 at 0, not −200."""
    doc, row = ctx.doc, ctx.row
    item = c.field(row, "item") if row else None
    if not item or c.d(c.field(row, "qty")) >= 0 and c.d(c.field(row, "amount")) >= 0:
        return []
    amount, qty = abs(c.d(c.field(row, "amount"))), abs(c.d(c.field(row, "qty")))
    if amount == 0 and qty == 0:
        return []
    return [
        {
            "cr": OFF_BALANCE_COMMISSION,
            "cr_subconto": build(OFF_BALANCE_COMMISSION, item=item, counterparty=c.field(row, "counterparty") or doc.counterparty),
            "amount": amount,
            "qty_cr": float(qty),
            "content": "Списано продані товари комітента",
        }
    ]


def _consignor_is_payer(doc) -> bool:
    """Whether the consignor is a VAT payer — by his ITN, the existing indicator (`counterparty_form.is_vat_payer`, T-3045):
    only a payer issues the tax invoice that gives the commission agent the credit (ПКУ ст. 198.6, 189.4)."""
    from beeone_app.counterparties.doctype.counterparty.counterparty_form import is_vat_payer

    return is_vat_payer(doc.get("counterparty"))


def _consignor_vat_credit(doc) -> Decimal:
    """VAT of the tax invoice of the consignor (ПКУ ст. 189.4, T-3027): the consignor supplies to the commission agent
    the value that is his — the sale less the commission — so the VAT of that part of the row (the rate is the row's).
    The agent's tax invoice to the buyer covers the whole sale (ВН-К2); the VAT left over, Σ VAT of the rows less this
    credit, is the VAT inside the commission, it is not charged separately."""
    total = Decimal(0)
    if not _consignor_is_payer(doc):
        return total
    for row in doc.get("inventory") or []:
        row_total, vat = c.d(c.field(row, "total")), c.d(c.field(row, "vat_amount"))
        if not c.field(row, "item") or not row_total or not vat:
            continue
        payable = row_total - c.d(c.field(row, "row_commission_amount"))
        total += (vat * payable / row_total).quantize(c.CENT, rounding=ROUND_HALF_UP)
    return total


def _commission_vat(doc) -> Decimal:
    """VAT inside the commission: Σ VAT of the sold rows (charged to the buyer, ВН-К2) less the credit of the consignor's tax
    invoice. A non-payer has none; a non-payer consignor issues no tax invoice, the VAT of the whole sale is not in the
    commission (T-3045)."""
    if not c.payer(doc) or not _consignor_is_payer(doc):
        return Decimal(0)
    vat = sum((c.d(c.field(r, "vat_amount")) for r in doc.get("inventory") or [] if c.field(r, "item")), Decimal(0))
    return vat - _consignor_vat_credit(doc)


@rule("ЗКт-2", CONSIGNOR, when=lambda ctx: c.d(ctx.doc.get("commission_amount")) > 0)
def rule_zkt_2(ctx: PostingContext) -> list[dict]:
    """Дт 685 Кт 703: the commission less the VAT inside it (ПКУ ст. 189.4): the VAT of the whole sale is already on 643 and
    the credit of the consignor's tax invoice on 644, the difference of the two is the VAT of the commission."""
    doc = ctx.doc
    amount = c.base(doc, c.d(doc.get("commission_amount")) - _commission_vat(doc))
    if amount <= 0:
        return []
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


@rule("ЗКт-3", CONSIGNOR, when=lambda ctx: c.payer(ctx.doc) and _consignor_vat_credit(ctx.doc) != 0)
def rule_zkt_3(ctx: PostingContext) -> list[dict]:
    """Дт 644 Кт 685: the VAT credit by the tax invoice of the consignor on the value that belongs to him (ПКУ ст. 189.4, 198.1)."""
    doc = ctx.doc
    return [
        {
            "dr": c.VAT_CREDIT,
            "dr_subconto": build(c.VAT_CREDIT, counterparty=doc.counterparty, settlement_document=(doc.doctype, doc.name)),
            "cr": "685",
            "cr_subconto": build("685", counterparty=doc.counterparty, contract=doc.contract),
            "amount": c.base(doc, _consignor_vat_credit(doc)),
            "content": "ПДВ за податковою накладною комітента",
        }
    ]


def _agent_borne_vat(doc) -> Decimal:
    """VAT of the whole sale (ВН-К2) that the agent cannot offset by a consignor's tax invoice: the consignor is not a payer."""
    if not c.payer(doc) or _consignor_is_payer(doc):
        return Decimal(0)
    return sum((c.d(c.field(r, "vat_amount")) for r in doc.get("inventory") or [] if c.field(r, "item")), Decimal(0))


@rule("ЗКт-4", CONSIGNOR, when=lambda ctx: _agent_borne_vat(ctx.doc) != 0)
def rule_zkt_4(ctx: PostingContext) -> list[dict]:
    """Дт 949 Кт 685: the VAT of the sale charged by the agent (ВН-К2) with no credit by a tax invoice of the consignor (a non-payer,
    ПКУ ст. 198.6, 189.4) is the agent's expense; the debt to the consignor stays «sale − commission» (T-3045)."""
    doc = ctx.doc
    return [
        {
            "dr": "949",
            "dr_subconto": c.lenient("949", income_expense_item=c.predefined_item("other_expenses"), department=doc.get("department")),
            "cr": "685",
            "cr_subconto": build("685", counterparty=doc.counterparty, contract=doc.contract),
            "amount": c.base(doc, _agent_borne_vat(doc)),
            "content": "ПДВ з продажу товарів комітента-неплатника ПДВ (без податкового кредиту)",
        }
    ]
