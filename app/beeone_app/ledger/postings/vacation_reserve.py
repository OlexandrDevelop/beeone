# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules of the vacation reserve in payroll: РЕЗ-6…РЕЗ-8 (BUH-264).

Source of truth: docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › зарплата»),
docs/зарплата/нарахування-зарплати.md, docs/зарплата/інвентаризація-резерву-відпусток.md.

- РЕЗ-6 Payroll Accrual: if the organization creates the vacation reserve, the accrual rows of the kind «Відпустка» and the
  ЄСВ of them are written off against 471 within its credit balance (the balance without this document; the accrual rows
  first, then the contributions, in the order of the rows): Дт 471 Кт 661 (Пр) / Кт 651 (ПЗ = `ssc`). The ЄСВ of the
  vacation pay is the share of a contribution row (kind «ssc» — the employer's, not «Відпустка») of the same employee and
  analytics that the vacation pay has in the accruals of that employee and analytics (T-2532).
  ЗП-1 / ЗП-5 post only what exceeds the balance (`reserve_cover` is subtracted from their amount).
  Storno (T-2815): a negative «Відпустка» row of a recalculation gives back the use of 471 of the same pay period, by red
  storno Дт 471 Кт 661 / Кт 651 with a minus. The vacation pay of the employee in the period after the storno keeps what 471
  covers: the storno part is max(0, used − (vacation pay before + storno)), at most the storno row; the part over the
  reserve is reversed by ЗП-1 first. The ЄСВ storno of the vacation pay gives back the same share of its vacation part,
  at most the ЄСВ the other accruals of the period wrote off against 471.
- РЕЗ-7 Vacation Reserve Inventory, `delta` > 0: Дт expense (СДВ = `vacation_expense_item` of the settings) Кт 471.
- РЕЗ-8 `delta` < 0: Дт 471 Кт 719 (СДВ = `reserve_release_item`) on |`delta`|.
"""

from decimal import Decimal

import frappe

from beeone_app.ledger import provisions
from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.resolver import account_for

ACCRUAL = "Payroll Accrual"
INVENTORY = "Vacation Reserve Inventory"
VACATION_KIND = "vacation_pay"
RESERVE_ACCOUNT = provisions.VACATION_RESERVE_ACCOUNT
INCOME_ACCOUNT = "719"
ACCRUALS, CONTRIBUTIONS = "accruals", "contributions"


def _creates_reserve(doc) -> bool:
    settings = provisions.settings_of(doc.organization)
    return bool(settings and settings.get("vacation_reserve"))


def _vacation_rows(doc, table: str) -> list:
    return [r for r in doc.get(table) or [] if c.field(r, "earning_kind") == VACATION_KIND and c.d(c.field(r, "amount")) > 0]


ANALYTICS = ("employee", "department", "business_line", "income_expense_item", "production_order")


def _key(row) -> tuple:
    return tuple(c.field(row, f) or None for f in ANALYTICS)


def _vacation_contributions(doc) -> list:
    """[(contribution row, its part on the vacation pay)]: the row × vacation pay / all accruals of the same employee and
    analytics (the contributions are split by the analytics of the accruals, А8)."""
    vacation, total = {}, {}
    for row in doc.get(ACCRUALS) or []:
        amount = c.d(c.field(row, "amount"))
        total[_key(row)] = total.get(_key(row), Decimal(0)) + amount
        if c.field(row, "earning_kind") == VACATION_KIND:
            vacation[_key(row)] = vacation.get(_key(row), Decimal(0)) + amount
    out = []
    for row in doc.get(CONTRIBUTIONS) or []:
        key, amount = _key(row), c.d(c.field(row, "amount"))
        if amount > 0 and vacation.get(key, 0) > 0 and total.get(key, 0) > 0:
            out.append((row, provisions.money(amount * min(vacation[key] / total[key], Decimal(1)))))
    return out


def _period_accruals(doc) -> list[str]:
    """The other posted accruals of the organization for the pay period of the document."""
    if not doc.get("pay_period"):
        return []
    filters = {"organization": doc.organization, "pay_period": doc.pay_period, "docstatus": 1}
    if doc.get("name"):
        filters["name"] = ["!=", doc.name]
    return frappe.get_all(ACCRUAL, filters=filters, pluck="name")


def _reserve_used(names: list[str], employees: set) -> tuple[dict, Decimal]:
    """({employee: vacation pay written off against 471}, ЄСВ written off against 471) by РЕЗ-6 of the accruals `names`."""
    used, ssc = {}, Decimal(0)
    if not names:
        return used, ssc
    slots = [f"subconto_cr_{i}" for i in (1, 2, 3)]
    for entry in frappe.get_all(
        provisions.LEDGER_ENTRY,
        filters={"registrar_type": ACCRUAL, "registrar": ["in", names], "rule_code": "РЕЗ-6", "account_dr": RESERVE_ACCOUNT},
        fields=["account_cr", "amount", *slots],
        limit_page_length=0,
    ):
        amount = c.d(entry.amount)
        if entry.account_cr == "651":
            ssc += amount
            continue
        employee = next((entry.get(slot) for slot in slots if entry.get(slot) in employees), None)
        if employee:
            used[employee] = used.get(employee, Decimal(0)) + amount
    return used, ssc


def _vacation_before(names: list[str], employees: set) -> dict:
    """{employee: vacation pay of the accruals `names`}."""
    result = {}
    if not names:
        return result
    for row in frappe.get_all(
        "Payroll Accrual Item",
        filters={"parenttype": ACCRUAL, "parent": ["in", names], "earning_kind": VACATION_KIND, "employee": ["in", list(employees)]},
        fields=["employee", "amount"],
        limit_page_length=0,
    ):
        result[row.employee] = result.get(row.employee, Decimal(0)) + c.d(row.amount)
    return result


def _storno(doc) -> dict:
    """{(table, idx of the row): the negative part of a storno row that gives back the use of 471} (T-2815)."""
    storno = [r for r in doc.get(ACCRUALS) or [] if c.field(r, "earning_kind") == VACATION_KIND and c.d(c.field(r, "amount")) < 0]
    if not storno:
        return {}
    employees = {c.field(r, "employee") for r in storno}
    names = _period_accruals(doc)
    used, ssc_used = _reserve_used(names, employees)
    before = _vacation_before(names, employees)
    total = {}
    for row in storno:
        employee = c.field(row, "employee")
        total[employee] = total.get(employee, Decimal(0)) + c.d(c.field(row, "amount"))
    # what 471 gives back by employee: the use over the vacation pay left after the storno
    left = {e: min(-total[e], max(used.get(e, Decimal(0)) - max(before.get(e, Decimal(0)) + total[e], Decimal(0)), Decimal(0))) for e in total}
    result, share, vacation = {}, {}, {}
    for row in storno:
        employee, amount = c.field(row, "employee"), c.d(c.field(row, "amount"))
        part = min(-amount, left[employee])
        left[employee] -= part
        if part > 0:
            result[(ACCRUALS, c.field(row, "idx"))] = -part
        vacation[_key(row)] = vacation.get(_key(row), Decimal(0)) + amount
        share[_key(row)] = share.get(_key(row), Decimal(0)) + part
    # the ЄСВ of the storno: its vacation part (the share of the vacation storno in the negative accruals of the same employee
    # and analytics) × the share of the vacation storno given back to 471
    negative = {}
    for row in doc.get(ACCRUALS) or []:
        amount = c.d(c.field(row, "amount"))
        if amount < 0:
            negative[_key(row)] = negative.get(_key(row), Decimal(0)) + amount
    ssc_left = max(ssc_used, Decimal(0))
    for row in doc.get(CONTRIBUTIONS) or []:
        key, amount = _key(row), c.d(c.field(row, "amount"))
        if amount >= 0 or not share.get(key):
            continue
        vacation_part = -amount * min(vacation[key] / negative[key], Decimal(1))
        part = min(provisions.money(vacation_part * share[key] / -vacation[key]), ssc_left)
        if part > 0:
            result[(CONTRIBUTIONS, c.field(row, "idx"))] = -part
            ssc_left -= part
    return result


def _allocation(doc) -> dict:
    """{(table, idx of the row): the part of the row covered by 471}; negative for a storno row (T-2815)."""
    if not _creates_reserve(doc):
        return {}
    result = _storno(doc)
    exclude = (ACCRUAL, doc.name) if doc.get("name") else None
    left = max(Decimal(str(provisions.reserve_credit_balance(doc.organization, RESERVE_ACCOUNT, doc.posting_date, exclude))), Decimal(0))
    rows = [(ACCRUALS, row, c.d(c.field(row, "amount"))) for row in _vacation_rows(doc, ACCRUALS)]
    rows += [(CONTRIBUTIONS, row, amount) for row, amount in _vacation_contributions(doc)]
    for table, row, amount in rows:
        part = min(amount, left)
        if part > 0:
            result[(table, c.field(row, "idx"))] = part
            left -= part
    return result


def reserve_cover(ctx: PostingContext) -> Decimal:
    """The part of the accrual / contribution row of the context that РЕЗ-6 writes off against 471 (zero for the other rows)."""
    row = ctx.row
    if row is None:
        return Decimal(0)
    table = ctx.source.partition(":")[2]
    return _allocation(ctx.doc).get((table, c.field(row, "idx")), Decimal(0))


@rule("РЕЗ-6", ACCRUAL, when=lambda ctx: bool(_allocation(ctx.doc)))
def rule_rez_6(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    tax = frappe.db.get_value("Tax Kind", {"code": "ssc"})
    entries = []
    for (table, idx), amount in _allocation(doc).items():
        row = next(r for r in doc.get(table) if c.field(r, "idx") == idx)
        if table == ACCRUALS:
            cr, cr_subconto = "661", c.lenient("661", employee=c.field(row, "employee"))
        else:
            cr, cr_subconto = "651", c.lenient("651", tax_kind=tax)
        entries.append(
            {
                "dr": RESERVE_ACCOUNT,
                "dr_subconto": c.lenient(RESERVE_ACCOUNT),
                "cr": cr,
                "cr_subconto": cr_subconto,
                "amount": amount,
                "content": "Відпускні за рахунок резерву",
            }
        )
    return entries


def _delta(doc) -> Decimal:
    return provisions.money(c.d(doc.get("delta")))


@rule("РЕЗ-7", INVENTORY, when=lambda ctx: _delta(ctx.doc) > 0)
def rule_rez_7(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    settings = provisions.settings_of(doc.organization)
    item = settings.get("vacation_expense_item") if settings else None
    account = account_for("income_expense", doc.organization, obj=item).account
    return [
        {
            "dr": account,
            "dr_subconto": c.lenient(account, income_expense_item=item),
            "cr": RESERVE_ACCOUNT,
            "cr_subconto": c.lenient(RESERVE_ACCOUNT),
            "amount": _delta(doc),
            "content": "Донараховано резерв відпусток",
        }
    ]


@rule("РЕЗ-8", INVENTORY, when=lambda ctx: _delta(ctx.doc) < 0)
def rule_rez_8(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    settings = provisions.settings_of(doc.organization)
    item = settings.get("reserve_release_item") if settings else None
    return [
        {
            "dr": RESERVE_ACCOUNT,
            "dr_subconto": c.lenient(RESERVE_ACCOUNT),
            "cr": INCOME_ACCOUNT,
            "cr_subconto": c.lenient(INCOME_ACCOUNT, income_expense_item=item),
            "amount": -_delta(doc),
            "content": "Сторно надлишку резерву відпусток",
        }
    ]
