# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules of Payroll Accrual: ЗП-1…ЗП-5 (T-2267).

Source of truth: docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › зарплата»).
The payment of salary is posted by the money documents (ВКО-5, СР-4); the payroll statement writes no entries.

- ЗП-1 Дт expense «Оплата праці» Кт 661 (employee) for every accrual row. The account of the expense is РО(доходи і витрати,
  стаття рядка): the installed default maps the item «Оплата праці» to 23. The benefits paid by the Pension Fund
  (sick_pay_fund, maternity_pay) go Дт 377 Кт 661 (T-2559), К of 377 = `pfu_counterparty` of the organization (T-2596).
  The reimbursement of the fund is НР-9 Дт 311 Кт 377 (money_bank.py). T-2829: the employer's days of a sick leave
  (sick_pay) and their ЄСВ go Дт 949, unless the row names its account.
- ЗП-2 / ЗП-3 withholding of PIT (641) and military levy (642): the deduction whose kind has the tax «pit» / «military_levy».
- ЗП-4 other withholdings: Дт 661 Кт 685 (К = payee of the withholding).
- ЗП-1 / ЗП-5 post the part of the vacation pay and its ESC that РЕЗ-6 does not write off against 471 (vacation_reserve.py).
- ЗП-5 employer's contribution: Дт expense «Відрахування на соціальні заходи» Кт 651 (ПЗ = the tax of the kind).
- ЗП-6 «Нарахування лише в бухобліку» (T-2721, як «Начисления проводки» 1С): Дт expense Кт 661; рядки не входять у розрахунок.
- Storno (T-2815): a negative row of a recalculation (accrual, PIT, military levy, other withholding, ЄСВ) is posted by red
  storno — the same Дт / Кт as the positive row with a minus (as 1С); the part of it that gives back 471 is РЕЗ-6.
"""

import frappe

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.subconto import build
from beeone_app.ledger.postings.vacation_reserve import reserve_cover
from beeone_app.ledger.resolver import account_for

ACCRUAL = "Payroll Accrual"
PIT, MILITARY_LEVY = "pit", "military_levy"


def _expense(doc, row, predefined: str) -> tuple[str, dict]:
    from beeone_app.payroll.absences import expense_account
    from beeone_app.payroll.expense_accounts import department_account

    item = c.field(row, "income_expense_item") or c.predefined_item(predefined)
    department = c.field(row, "department") or doc.get("department")
    # «Рахунок витрат» рядка — як «Способ отражения» працівника в 1С (T-2720); дні лікарняного роботодавця — 949 (T-2829);
    # далі рахунок підрозділу 23/91/92/93 (T-3041, Інструкція № 291), далі стаття витрат
    account = expense_account({"expense_account": c.field(row, "expense_account"), "earning_kind": c.field(row, "earning_kind")}) \
        or department_account(department) \
        or account_for("income_expense", doc.organization, obj=item).account
    return account, c.lenient(account, income_expense_item=item, department=department)


def _tax_code(row) -> tuple[str | None, str | None]:
    """The tax kind (name, code) of the earning / deduction kind of the row."""
    tax = frappe.db.get_value("Earning Deduction Kind", c.field(row, "earning_kind"), "tax") if c.field(row, "earning_kind") else None
    return tax, (frappe.db.get_value("Tax Kind", tax, "code") if tax else None)


def _uncovered(ctx: PostingContext):
    """The amount of the row that is not written off against the vacation reserve 471 (РЕЗ-6)."""
    return c.d(c.field(ctx.row, "amount")) - reserve_cover(ctx)


# the benefits paid by the Pension Fund: Дт 377 (the claim to ПФУ) instead of an expense (лікарняний.md; T-2829: 377, not 378,
# and Кт 661, not 663 — the decision and the parity with 1С are in лікарняний.md, «Ознаки видів і проводки»)
FUND_KINDS = ("sick_pay_fund", "maternity_pay")
FUND_ACCOUNT = "377"


@rule("ЗП-1", ACCRUAL, source="table:accruals", when=lambda ctx: bool(ctx.row) and _uncovered(ctx) != 0)
def rule_zp_1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    if c.field(row, "earning_kind") in FUND_KINDS:
        pfu = frappe.db.get_value("Organization", doc.organization, "pfu_counterparty")
        account, subconto = FUND_ACCOUNT, c.lenient(FUND_ACCOUNT, counterparty=pfu)
    else:
        account, subconto = _expense(doc, row, "payroll")
    return [
        {
            "dr": account,
            "dr_subconto": subconto,
            "cr": "661",
            "cr_subconto": c.lenient("661", employee=c.field(row, "employee")),
            "amount": _uncovered(ctx),
            "content": "Нараховано зарплату",
        }
    ]


def _deduction(code: str | None):
    def when(ctx: PostingContext) -> bool:
        if not ctx.row or c.d(c.field(ctx.row, "amount")) == 0:
            return False
        tax_code = _tax_code(ctx.row)[1]
        return tax_code == code if code else tax_code not in (PIT, MILITARY_LEVY)

    return when


def _withholding(ctx: PostingContext, content: str) -> list[dict]:
    row = ctx.row
    tax = _tax_code(row)[0]
    account = frappe.db.get_value("Tax Kind", tax, "account") or "641"
    return [
        {
            "dr": "661",
            "dr_subconto": c.lenient("661", employee=c.field(row, "employee")),
            "cr": account,
            "cr_subconto": c.lenient(account, tax_kind=tax),
            "amount": c.d(c.field(row, "amount")),
            "content": content,
        }
    ]


@rule("ЗП-2", ACCRUAL, source="table:deductions", when=_deduction(PIT))
def rule_zp_2(ctx: PostingContext) -> list[dict]:
    return _withholding(ctx, "Утримано ПДФО")


@rule("ЗП-3", ACCRUAL, source="table:deductions", when=_deduction(MILITARY_LEVY))
def rule_zp_3(ctx: PostingContext) -> list[dict]:
    return _withholding(ctx, "Утримано військовий збір")


@rule("ЗП-4", ACCRUAL, source="table:deductions", when=_deduction(None))
def rule_zp_4(ctx: PostingContext) -> list[dict]:
    row = ctx.row
    payee = frappe.db.get_value("Earning Deduction Kind", c.field(row, "earning_kind"), "payee") if c.field(row, "earning_kind") else None
    if c.field(row, "writ_of_execution"):
        payee = c.field(row, "payee")
    account = "6853" if c.field(row, "writ_of_execution") else "685"
    return [
        {
            "dr": "661",
            "dr_subconto": c.lenient("661", employee=c.field(row, "employee")),
            "cr": account,
            "cr_subconto": c.lenient(account, counterparty=payee),
            "amount": c.d(c.field(row, "amount")),
            "content": "Інші утримання",
        }
    ]


@rule("ЗП-6", ACCRUAL, source="table:ledger_accruals", when=lambda ctx: bool(ctx.row) and c.d(c.field(ctx.row, "amount")) != 0)
def rule_zp_6(ctx: PostingContext) -> list[dict]:
    """Нарахування лише в бухобліку (як «Начисления проводки» 1С, T-2721): Дт витрат Кт 661, як ЗП-1."""
    doc, row = ctx.doc, ctx.row
    account, subconto = _expense(doc, row, "payroll")
    return [
        {
            "dr": account,
            "dr_subconto": subconto,
            "cr": "661",
            "cr_subconto": c.lenient("661", employee=c.field(row, "employee")),
            "amount": c.d(c.field(row, "amount")),
            "content": "Нараховано зарплату (лише бухоблік)",
        }
    ]


@rule("ЗП-5", ACCRUAL, source="table:contributions", when=lambda ctx: bool(ctx.row) and _uncovered(ctx) != 0)
def rule_zp_5(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    account, subconto = _expense(doc, row, "social_contributions")
    tax = _tax_code(row)[0] or frappe.db.get_value("Tax Kind", {"code": "ssc"})
    return [
        {
            "dr": account,
            "dr_subconto": subconto,
            "cr": "651",
            "cr_subconto": c.lenient("651", tax_kind=tax),
            "amount": _uncovered(ctx),
            "content": "Нараховано ЄСВ",
        }
    ]


@rule('ДЕП-1', 'Payroll Deposit', source='table:employees')
def deposit_wages(ctx):
    return [dict(dr='661', cr='662', amount=c.d(ctx.row.amount),
        dr_subconto=build('661', employee=ctx.row.employee),
        cr_subconto=build('662', employee=ctx.row.employee), content='Депоновано зарплату')]


def _deposit_payout(ctx):
    from beeone_app.payroll.deposits import is_deposit_payment

    return is_deposit_payment(ctx.doc)


@rule('ДЕП-2', 'Cash Payment', when=_deposit_payout)
@rule('ДЕП-3', 'Bank Payment', when=_deposit_payout)
def pay_depositor(ctx):
    from beeone_app.payroll.statement_payments import distribute
    from beeone_app.ledger.postings.money_cash import cash_money_side
    from beeone_app.money.doctype.bank_payment.bank_payment import _with_bank

    doc = ctx.doc
    rows = [dict(dr='662', dr_subconto=build('662', employee=r['employee']),
        amount=c.d(r['amount']), content='Виплата депонованої зарплати')
        for r in distribute(doc.payroll_sheet, doc.document_amount, exclude=(doc.doctype, doc.name))]
    if doc.doctype == 'Bank Payment':
        return _with_bank(doc, rows)
    return [{**r, **cash_money_side(doc, 'cr', r['amount'], r['amount'])} for r in rows]
