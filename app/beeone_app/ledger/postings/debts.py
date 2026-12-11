# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules of the subsystem «взаєморозрахунки»: ВЗЛ-1…ВЗЛ-3, КБ-1…КБ-4 (T-2267).

Source of truth: docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › взаєморозрахунки»), А4.

- Debt Offset: every movement of the settlement registers is one side of an entry (А4); the sides are paired by amount.
  Customers: a receipt is a debit, an expense a credit; suppliers the other way round. The offset of an advance
  (`advance_offset`): the advance side is the debit for a customer and the credit for a supplier.
  ВЗЛ-1 counter claims and advance offset, ВЗЛ-2 transfer of a debt, ВЗЛ-3 between organizations (the entries of the
  organization of the document: the mirror side of the second organization is its own document set).
- Debt Adjustment: КБ-1 write-off of a receivable, КБ-2 the same at the expense of the reserve (+ off-balance 071),
  КБ-3 write-off of a payable, КБ-4 manual correction (949 / 719 by the sign).
"""

from decimal import ROUND_HALF_UP, Decimal

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.settlements import entries_from_movements

OFFSET = "Debt Offset"
ADJUSTMENT = "Debt Adjustment"
CUSTOMERS, SUPPLIERS = "Customer Settlements", "Supplier Settlements"
RESERVE, BAD_DEBT, WRITTEN_OFF = "38", "944", "071"


def _half(doc, register: str, row: dict, side: str) -> dict:
    """One side of an entry for the movement (account, subconto, currency amount by А4)."""
    entries = entries_from_movements(doc, register, {"debt": side, "advance": side}, movements=[row])
    return entries[0] if entries else {}


def _rows(doc, register: str) -> list[dict]:
    return [
        row
        for row in c.register_rows(doc, register)
        if row["amount"] and (not row.get("organization") or row["organization"] == doc.organization)
    ]


def _side(register: str, row: dict, advance_offset: bool) -> str:
    receipt = row.get("direction") == "receipt"
    if advance_offset:
        advance = c.movement_type(row) == "advance"
        return "dr" if (advance == (register == CUSTOMERS)) else "cr"
    return "dr" if receipt == (register == CUSTOMERS) else "cr"


def _pair(halves_dr: list[dict], halves_cr: list[dict], content: str) -> list[dict]:
    """Entries that pair the debit halves with the credit halves, amount by amount."""
    entries = []
    dr = [dict(h) for h in halves_dr]
    cr = [dict(h) for h in halves_cr]
    i = j = 0
    left_dr = c.d(dr[0]["amount"]) if dr else Decimal(0)
    left_cr = c.d(cr[0]["amount"]) if cr else Decimal(0)
    while i < len(dr) and j < len(cr):
        part = min(left_dr, left_cr)
        entry = {"content": content, "amount": part}
        for half, left, source in ((dr[i], left_dr, "dr"), (cr[j], left_cr, "cr")):
            total = c.d(half["amount"])
            for key, value in half.items():
                if key == "amount":
                    continue
                if key.startswith("currency_amount_"):
                    value = (c.d(value) * part / total).quantize(c.CENT, rounding=ROUND_HALF_UP) if total else value
                entry[key] = value
        entries.append(entry)
        left_dr -= part
        left_cr -= part
        if left_dr <= 0:
            i += 1
            left_dr = c.d(dr[i]["amount"]) if i < len(dr) else Decimal(0)
        if left_cr <= 0:
            j += 1
            left_cr = c.d(cr[j]["amount"]) if j < len(cr) else Decimal(0)
    return entries


def _offset_entries(doc, content: str) -> list[dict]:
    advance_offset = c.kind(doc) == "advance_offset"
    debits, credits = [], []
    for register in (CUSTOMERS, SUPPLIERS):
        for row in _rows(doc, register):
            side = _side(register, row, advance_offset)
            half = _half(doc, register, row, side)
            if half:
                (debits if side == "dr" else credits).append(half)
    return _pair(debits, credits, content)


@rule("ВЗЛ-1", OFFSET, when=lambda ctx: c.kind(ctx.doc) in ("counter_claims", "advance_offset"))
def rule_vzl_1(ctx: PostingContext) -> list[dict]:
    return _offset_entries(ctx.doc, "Взаємозалік заборгованості")


@rule("ВЗЛ-2", OFFSET, when=lambda ctx: c.kind(ctx.doc) == "debt_transfer")
def rule_vzl_2(ctx: PostingContext) -> list[dict]:
    return _offset_entries(ctx.doc, "Перенесення заборгованості")


@rule("ВЗЛ-3", OFFSET, when=lambda ctx: c.kind(ctx.doc) == "inter_organization")
def rule_vzl_3(ctx: PostingContext) -> list[dict]:
    return _offset_entries(ctx.doc, "Взаємозалік між організаціями")


# ---------------------------------------------------------------- Debt Adjustment


def _item(doc, predefined: str):
    return doc.get("income_expense_item") or c.predefined_item(predefined)


def _with_half(doc, register: str, row: dict, side: str, other: dict, content: str) -> list[dict]:
    half = _half(doc, register, row, side)
    if not half:
        return []
    return [{**half, **other, "content": content}]


@rule("КБ-1", ADJUSTMENT, source="register:Customer Settlements", when=lambda ctx: c.kind(ctx.doc) == "write_off_receivable" and not ctx.doc.get("reserve_created") and bool(ctx.row))
def rule_kb_1(ctx: PostingContext) -> list[dict]:
    row = c.plain(ctx.row)
    other = {"dr": BAD_DEBT, "dr_subconto": c.lenient(BAD_DEBT, counterparty=row.get("counterparty"))}
    return _with_half(ctx.doc, CUSTOMERS, row, "cr", other, "Списання безнадійної заборгованості")


@rule("КБ-2", ADJUSTMENT, source="register:Customer Settlements", when=lambda ctx: c.kind(ctx.doc) == "write_off_receivable" and bool(ctx.doc.get("reserve_created")) and bool(ctx.row))
def rule_kb_2(ctx: PostingContext) -> list[dict]:
    row = c.plain(ctx.row)
    other = {"dr": RESERVE, "dr_subconto": c.lenient(RESERVE, counterparty=row.get("counterparty"))}
    entries = _with_half(ctx.doc, CUSTOMERS, row, "cr", other, "Списання за рахунок резерву")
    if entries:
        entries.append(
            {
                "dr": WRITTEN_OFF,
                "dr_subconto": c.lenient(WRITTEN_OFF, counterparty=row.get("counterparty")),
                "amount": row["amount"],
                "content": "Облік списаної заборгованості на забалансі (071)",
            }
        )
    return entries


@rule("КБ-3", ADJUSTMENT, source="register:Supplier Settlements", when=lambda ctx: c.kind(ctx.doc) == "write_off_payable" and bool(ctx.row))
def rule_kb_3(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    row = c.plain(ctx.row)
    item = c.predefined_item("payable_write_off_income")
    other = {"cr": "719", "cr_subconto": c.lenient("719", income_expense_item=item)}
    return _with_half(doc, SUPPLIERS, row, "dr", other, "Списання кредиторської заборгованості")


def _manual(doc, register: str, row: dict) -> list[dict]:
    """Дт settlements Кт 719 for an increase of a receivable / a decrease of a payable, Дт 949 Кт settlements otherwise."""
    receipt = row.get("direction") == "receipt"
    # the receipt of a customer register (a receivable grows) and the expense of a supplier register (a payable falls)
    # are the income of the organization; the other two are its expense
    if receipt == (register == CUSTOMERS):
        item = _item(doc, "other_income")
        other = {"cr": "719", "cr_subconto": c.lenient("719", income_expense_item=item)}
        side = "dr"
    else:
        item = _item(doc, "other_expenses")
        other = {"dr": "949", "dr_subconto": c.lenient("949", income_expense_item=item, department=doc.get("department"))}
        side = "cr"
    return _with_half(doc, register, row, side, other, "Коригування заборгованості")


@rule("КБ-4", ADJUSTMENT, when=lambda ctx: c.kind(ctx.doc) == "manual")
def rule_kb_4(ctx: PostingContext) -> list[dict]:
    entries = []
    for register in (CUSTOMERS, SUPPLIERS):
        for row in c.register_rows(ctx.doc, register):
            if row["amount"]:
                entries.extend(_manual(ctx.doc, register, row))
    return entries
