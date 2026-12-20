# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules of the subsystem «взаєморозрахунки»: ВЗЛ-1…ВЗЛ-3, КБ-1…КБ-4 (T-2267).

Source of truth: docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › взаєморозрахунки»), А4.

- Debt Offset: every movement of the settlement registers is one side of an entry (А4); the sides are paired by amount.
  Customers: a receipt is a debit, an expense a credit; suppliers the other way round. The offset of an advance
  (`advance_offset`): the advance side is the debit for a customer and the credit for a supplier.
  When the sides differ in the accounting currency (a foreign-currency contract: the advance and the debt have different
  book values), the larger side is closed in full and the difference is the exchange difference of the settlement
  (НП(С)БО 21 п. 8, T-3023): a receivable / advance given settled for less — Дт 945, a payable settled for less — Кт 714 (see `_exchange_difference`).
  ВЗЛ-1 counter claims and advance offset, ВЗЛ-2 transfer of a debt, ВЗЛ-3 between organizations (the entries of the
  organization of the document: the mirror side of the second organization is its own document set).
- Debt Adjustment: КБ-1 write-off of a receivable, КБ-2 the same at the expense of the reserve (not over the balance of 38, the rest 944), both with off-balance 071,
  КБ-3 write-off of a payable (717), КБ-4 manual correction (949 / 719 by the sign).
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.settlements import entries_from_movements

OFFSET = "Debt Offset"
ADJUSTMENT = "Debt Adjustment"
CUSTOMERS, SUPPLIERS = "Customer Settlements", "Supplier Settlements"
RESERVE, BAD_DEBT, WRITTEN_OFF = "38", "944", "071"
PAYABLE_INCOME = "717"  # T-2825: written-off payable is 717 (Інструкція № 291), not 719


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
    # an advance moves against the debt (НП(С)БО 21, Інструкція № 291): a received advance is a liability (Кт 681), an
    # advance given an asset (Дт 371), so for the same register direction its side is the opposite one (T-3024)
    if c.movement_type(row) == "advance":
        receipt = not receipt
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


def _exchange_difference(debits: list[dict], credits: list[dict], content: str) -> list[dict]:
    """Cut the larger side down to the smaller one and return the entries of the difference on the cut halves.

    The currency amounts of the cut halves stay whole: the currency debt is closed completely, the rest of its book value
    is the exchange difference (a larger debit side — Кт 714, a larger credit side — Дт 945; the currency amount of the
    entry is 0, the subconto is that of the settlement account). Only halves of a foreign currency are cut; one-sided
    documents (an empty side) and differences in the accounting currency give nothing (as before)."""
    if not debits or not credits:
        return []
    total_dr = sum((c.d(h["amount"]) for h in debits), Decimal(0))
    total_cr = sum((c.d(h["amount"]) for h in credits), Decimal(0))
    difference = total_dr - total_cr
    if not difference:
        return []
    larger, side = (debits, "dr") if difference > 0 else (credits, "cr")
    left = abs(difference)
    cuts = []
    for half in reversed(larger):
        currency = half.get(f"currency_{side}")
        if not left or not currency or not c.is_foreign(currency):
            continue
        part = min(left, c.d(half["amount"]))
        if part <= 0:
            continue
        half["amount"] = c.d(half["amount"]) - part
        cuts.append((half, part, currency))
        left -= part
    if left:  # the part of the difference that could not be cut stays as before: not posted, nothing is cut
        for half, part, _currency in cuts:
            half["amount"] = c.d(half["amount"]) + part
        return []
    entries = []
    for half, part, currency in cuts:
        subconto = half.get(f"{side}_subconto") or {}
        zero = {f"currency_{side}": currency, f"currency_amount_{side}": Decimal(0)}
        if side == "dr":
            entries.append({"content": content, "amount": part, "dr": half["dr"], "dr_subconto": subconto, "cr": "714", "cr_subconto": {}, **zero})
        else:
            entries.append({"content": content, "amount": part, "dr": "945", "dr_subconto": {}, "cr": half["cr"], "cr_subconto": subconto, **zero})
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
    difference = _exchange_difference(debits, credits, "Курсова різниця при розрахунках")
    return [*_pair(debits, credits, content), *difference]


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


def _scaled(entry: dict, part: Decimal, total: Decimal) -> dict:
    """The entry for `part` of the `total` amount: the currency amounts follow the share."""
    result = {**entry, "amount": part}
    for key, value in entry.items():
        if key.startswith("currency_amount_") and total:
            result[key] = (c.d(value) * part / total).quantize(c.CENT, rounding=ROUND_HALF_UP)
    return result


def _off_balance(row: dict) -> dict:
    """Дт 071 (one-sided): every written-off bad debt is kept off the balance sheet (НП(С)БО 10, Інструкція № 291)."""
    return {
        "dr": WRITTEN_OFF,
        "dr_subconto": c.lenient(WRITTEN_OFF, counterparty=row.get("counterparty")),
        "amount": row["amount"],
        "content": "Облік списаної заборгованості на забалансі (071)",
    }


def _reserve_part(ctx: PostingContext, row: dict) -> Decimal:
    """The part of the write-off covered by the balance of 38 of the counterparty: the earlier rows of the same document
    take their share of the balance first (the rows are posted one by one, in the order of the register)."""
    from beeone_app.ledger import provisions

    doc = ctx.doc
    rows = c.register_rows(doc, CUSTOMERS)
    flags = getattr(doc, "flags", None)
    if flags is None:
        flags = frappe._dict()
        doc.flags = flags
    seen = flags.get("write_off_rows") or []
    if len(seen) >= len(rows):  # the previous posting of the document has passed all its rows
        seen = []
    if not any(item is ctx.row for item in seen):
        seen.append(ctx.row)
    flags.write_off_rows = seen
    index = next(i for i, item in enumerate(seen) if item is ctx.row)
    counterparty = row.get("counterparty")
    exclude = (doc.doctype, doc.name) if doc.get("name") else None
    balance = c.d(provisions.reserve_balances(doc.organization, doc.posting_date, exclude).get(counterparty) or 0)
    for earlier in rows[:index]:
        if earlier.get("counterparty") == counterparty:
            balance -= min(c.d(earlier["amount"]), max(balance, Decimal(0)))
    return min(c.d(row["amount"]), max(balance, Decimal(0)))


@rule("КБ-1", ADJUSTMENT, source="register:Customer Settlements", when=lambda ctx: c.kind(ctx.doc) == "write_off_receivable" and not ctx.doc.get("reserve_created") and bool(ctx.row))
def rule_kb_1(ctx: PostingContext) -> list[dict]:
    row = c.plain(ctx.row)
    other = {"dr": BAD_DEBT, "dr_subconto": c.lenient(BAD_DEBT, counterparty=row.get("counterparty"))}
    entries = _with_half(ctx.doc, CUSTOMERS, row, "cr", other, "Списання безнадійної заборгованості")
    return [*entries, _off_balance(row)] if entries else []


@rule("КБ-2", ADJUSTMENT, source="register:Customer Settlements", when=lambda ctx: c.kind(ctx.doc) == "write_off_receivable" and bool(ctx.doc.get("reserve_created")) and bool(ctx.row))
def rule_kb_2(ctx: PostingContext) -> list[dict]:
    """Дт 38 Кт 361 not over the balance of 38 of the counterparty, the excess Дт 944 Кт 361; Дт 071 on the whole sum."""
    row = c.plain(ctx.row)
    counterparty = row.get("counterparty")
    covered = _reserve_part(ctx, row)
    total = c.d(row["amount"])
    entries = []
    for account, part, content in (
        (RESERVE, covered, "Списання за рахунок резерву"),
        (BAD_DEBT, total - covered, "Списання безнадійної заборгованості понад резерв"),
    ):
        if part <= 0:
            continue
        other = {"dr": account, "dr_subconto": c.lenient(account, counterparty=counterparty)}
        for entry in _with_half(ctx.doc, CUSTOMERS, row, "cr", other, content):
            entries.append(_scaled(entry, part, total))
    return [*entries, _off_balance(row)] if entries else []


@rule("КБ-3", ADJUSTMENT, source="register:Supplier Settlements", when=lambda ctx: c.kind(ctx.doc) == "write_off_payable" and bool(ctx.row))
def rule_kb_3(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    row = c.plain(ctx.row)
    item = c.predefined_item("payable_write_off_income")
    other = {"cr": PAYABLE_INCOME, "cr_subconto": c.lenient(PAYABLE_INCOME, income_expense_item=item)}
    return _with_half(doc, SUPPLIERS, row, "dr", other, "Списання кредиторської заборгованості")


def _manual(doc, register: str, row: dict) -> list[dict]:
    """Дт settlements Кт 719 for an increase of a receivable / a decrease of a payable, Дт 949 Кт settlements otherwise.

    An advance is the opposite: an increase of a received advance (681) is Дт 949 Кт 681, its decrease Дт 681 Кт 719;
    an increase of an advance given (371) is Дт 371 Кт 719, its decrease Дт 949 Кт 371."""
    receipt = row.get("direction") == "receipt"
    if c.movement_type(row) == "advance":  # an advance moves against the debt: 681 is a liability, 371 an asset (T-3024)
        receipt = not receipt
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
