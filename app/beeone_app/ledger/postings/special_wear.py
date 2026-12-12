# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules of special wear: СО-1…СО-6 (BUH-224).

Source of truth: docs/бухоблік/проводки-документів.md («майно»), docs/майно/передача-спецодягу-в-експлуатацію.md,
docs/майно/списання-вартості-спецодягу.md, docs/майно/повернення-спецодягу.md, docs/майно/списання-спецодягу.md.

- СО-1: Special Wear Issue, method «100 %» or «50 % + 50 %»: Дт РО(доходи і витрати, `income_expense_item`) (СДВ; П = `department`)
  Кт 22 (Н; С = `warehouse`) on `expensed` of the row, the quantity in Кт. Every method (also «Рівномірно»): the off-balance
  Дт 029 (Н) on the whole `cost` of the row with the quantity (T-2832).
- СО-2: method «50 % + 50 %» or «Рівномірно»: Дт 39 (СДВ) Кт 22 (Н; С) on `cost − expensed`; the quantity in Кт only for «Рівномірно».
- СО-3: Special Wear Monthly Writeoff, per row of «Розрахунок»: Дт РО(доходи і витрати, стаття партії) (СДВ; П = підрозділ партії)
  Кт 39 (СДВ) on `amount`.
- СО-4: Special Wear Return, per row of «Розподіл за партіями», `cost − unexpensed` > 0: Дт 22 (Н; С = `warehouse`)
  Кт РО(доходи і витрати, стаття партії) (СДВ; П) on `cost − unexpensed`, the quantity in Дт. Every row: Кт 029 (Н) on `cost`
  with the quantity (T-2832).
- СО-5: `unexpensed` > 0: Дт 22 (Н; С) Кт 39 (СДВ) on `unexpensed`, the quantity in Дт when СО-4 of the row is 0.
- СО-6: Special Wear Writeoff, per row of «Розподіл за партіями», `unexpensed` > 0: Дт РО(доходи і витрати, стаття партії) (СДВ; П)
  Кт 39 (СДВ) on `unexpensed`. Every row: Кт 029 (Н) on `cost` with the quantity (T-2832).

The deferral of the cost through 39 stays for the methods «50 % + 50 %» and «Рівномірно» (up to 12 months): decision of T-2832,
docs/майно/передача-спецодягу-в-експлуатацію.md; an item over 12 months is a МНМА on 112 (document «Прийняття до обліку майна»).
"""

from decimal import ROUND_HALF_UP

import frappe

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.subconto import build
from beeone_app.ledger.resolver import account_for

ISSUE = "Special Wear Issue"
MONTHLY = "Special Wear Monthly Writeoff"
RETURN = "Special Wear Return"
WRITEOFF = "Special Wear Writeoff"
DEFERRED = "39"
AT_ONCE, HALF, EVEN = "at_once", "half", "even"
ZERO = c.d(0)


def _money(value):
    return c.d(value).quantize(c.CENT, rounding=ROUND_HALF_UP)


def _expense(doc, item, department) -> tuple[str, dict]:
    account = c.expense_account(doc, item)
    return account, c.lenient(account, income_expense_item=item, department=department)


def _deferred(item) -> dict:
    return c.lenient(DEFERRED, income_expense_item=item)


def _stock(doc, item, warehouse) -> tuple[str, dict]:
    account = account_for("stock", doc.organization, obj=item, warehouse=warehouse).account
    return account, build(account, item=item, warehouse=warehouse)


def _has_item(ctx: PostingContext) -> bool:
    return bool(ctx.row) and bool(c.field(ctx.row, "item"))


def _issue_split(ctx: PostingContext) -> tuple:
    row = ctx.row
    cost = _money(c.field(row, "cost"))
    expensed = _money(c.field(row, "expensed"))
    return cost, expensed, cost - expensed


@rule("СО-1", ISSUE, source="table:items", when=_has_item)
def rule_so_1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    cost, expensed, _rest = _issue_split(ctx)
    in_use = _in_use(row, cost, "Dr")
    if doc.get("writeoff_method") not in (AT_ONCE, HALF) or expensed <= 0:
        return in_use
    item, warehouse = c.field(row, "item"), doc.get("warehouse")
    dr, dr_subconto = _expense(doc, doc.get("income_expense_item"), doc.get("department"))
    cr, cr_subconto = _stock(doc, item, warehouse)
    return [
        {
            "dr": dr,
            "dr_subconto": dr_subconto,
            "cr": cr,
            "cr_subconto": cr_subconto,
            "amount": expensed,
            "qty_cr": float(c.d(c.field(row, "quantity"))),
            "content": "Спецодяг передано в експлуатацію (витрати)",
        }
    ] + in_use


IN_USE = "029"


def _in_use(row, amount, side) -> list[dict]:
    """Як 1С (T-2722, T-2832): малоцінні в експлуатації — позабалансовий рахунок 029 (якщо він є в плані рахунків) за повною
    вартістю предмета: Дт при передачі в експлуатацію, Кт при поверненні на склад і списанні."""
    if not frappe.db.exists("Ledger Account", IN_USE) or amount <= 0:
        return []
    key = side.lower()
    return [{key: IN_USE, f"{key}_subconto": c.lenient(IN_USE, item=c.field(row, "item")), "amount": amount,
        f"qty_{key}": float(c.d(c.field(row, "quantity"))),
        "content": "Малоцінні активи в експлуатації" if side == "Dr" else "Малоцінні активи виведено з експлуатації"}]


@rule("СО-2", ISSUE, source="table:items", when=_has_item)
def rule_so_2(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    method = doc.get("writeoff_method")
    if method not in (HALF, EVEN):
        return []
    _cost, _expensed, rest = _issue_split(ctx)
    if rest <= 0:
        return []
    item, warehouse = c.field(row, "item"), doc.get("warehouse")
    cr, cr_subconto = _stock(doc, item, warehouse)
    entry = {
        "dr": DEFERRED,
        "dr_subconto": _deferred(doc.get("income_expense_item")),
        "cr": cr,
        "cr_subconto": cr_subconto,
        "amount": rest,
        "content": "Вартість спецодягу до розподілу",
    }
    if method == EVEN:
        entry["qty_cr"] = float(c.d(c.field(row, "quantity")))
    return [entry]


def _lot_issue(issue_line) -> dict:
    name = str(issue_line).rsplit(":", 1)[0]
    return frappe.db.get_value(ISSUE, name, ["income_expense_item", "department"], as_dict=True) or {}


@rule("СО-3", MONTHLY, source="table:lines", when=lambda ctx: bool(ctx.row) and bool(c.field(ctx.row, "issue_line")))
def rule_so_3(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    amount = _money(c.field(row, "amount"))
    if amount <= 0:
        return []
    lot = _lot_issue(c.field(row, "issue_line"))
    item = lot.get("income_expense_item")
    dr, dr_subconto = _expense(doc, item, lot.get("department"))
    return [
        {
            "dr": dr,
            "dr_subconto": dr_subconto,
            "cr": DEFERRED,
            "cr_subconto": _deferred(item),
            "amount": amount,
            "content": "Списано вартість спецодягу за місяць",
        }
    ]


def _has_allocation(ctx: PostingContext) -> bool:
    return bool(ctx.row) and bool(c.field(ctx.row, "item"))


def _allocation(ctx: PostingContext) -> tuple:
    row = ctx.row
    cost = _money(c.field(row, "cost"))
    unexpensed = _money(c.field(row, "unexpensed"))
    return cost - unexpensed, unexpensed


@rule("СО-4", RETURN, source="table:allocations", when=_has_allocation)
def rule_so_4(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    expensed, _unexpensed = _allocation(ctx)
    out = _in_use(row, _money(c.field(row, "cost")), "Cr")
    if expensed <= 0:
        return out
    item = c.field(row, "income_expense_item")
    dr, dr_subconto = _stock(doc, c.field(row, "item"), doc.get("warehouse"))
    cr, cr_subconto = _expense(doc, item, c.field(row, "department"))
    return [
        {
            "dr": dr,
            "dr_subconto": dr_subconto,
            "cr": cr,
            "cr_subconto": cr_subconto,
            "amount": expensed,
            "qty_dr": float(c.d(c.field(row, "quantity"))),
            "content": "Повернення спецодягу: відновлення витрат",
        }
    ] + out


@rule("СО-5", RETURN, source="table:allocations", when=_has_allocation)
def rule_so_5(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    expensed, unexpensed = _allocation(ctx)
    if unexpensed <= 0:
        return []
    dr, dr_subconto = _stock(doc, c.field(row, "item"), doc.get("warehouse"))
    entry = {
        "dr": dr,
        "dr_subconto": dr_subconto,
        "cr": DEFERRED,
        "cr_subconto": _deferred(c.field(row, "income_expense_item")),
        "amount": unexpensed,
        "content": "Повернення спецодягу: несписана вартість",
    }
    if expensed <= 0:
        entry["qty_dr"] = float(c.d(c.field(row, "quantity")))
    return [entry]


@rule("СО-6", WRITEOFF, source="table:allocations", when=_has_allocation)
def rule_so_6(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    _expensed, unexpensed = _allocation(ctx)
    out = _in_use(row, _money(c.field(row, "cost")), "Cr")
    if unexpensed <= 0:
        return out
    item = c.field(row, "income_expense_item")
    dr, dr_subconto = _expense(doc, item, c.field(row, "department"))
    return [
        {
            "dr": dr,
            "dr_subconto": dr_subconto,
            "cr": DEFERRED,
            "cr_subconto": _deferred(item),
            "amount": unexpensed,
            "content": "Списано спецодяг з експлуатації",
        }
    ] + out
