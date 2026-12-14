# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Deferred income of services (account 69) and revenue of long service contracts by the degree of completion
(П(С)БО 15, T-2867).

Source of truth: docs/бухоблік/доходи-майбутніх-періодів.md, docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ ›
доходи майбутніх періодів і визнання доходу»), docs/бухоблік/закриття-періоду.md («К1»).

- ДМП-1 (Deferred Income): Дт РО(розрахунки, Д) (К; Д; ДР = цей документ) Кт 69 (СДВ) on `amount`.
- ДМП-2 is written by the closing step К1 (rule code К1): for every month of the schedule Дт 69 Кт РО(дохід, Н) (НГ).
- ВД-1 (Revenue Recognition): Дт РО(розрахунки, Д) Кт РО(дохід, Н) (НГ) on `amount` — the revenue of the period by the
  degree of completion (П(С)БО 15 п. 10, 11).

The act of the same contract does not post the revenue again: `absorbed_by_act` is the part of the act (without VAT) that the
recognized revenue already covers; АВР-1 leaves it out (the debt of the act is the sum of the recognized revenue and the rest).
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import get_first_day, getdate

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c

DEFERRED = "Deferred Income"
RECOGNITION = "Revenue Recognition"
ACT = "Service Act"
DEFERRED_ACCOUNT = "69"
CENT = Decimal("0.01")
WORKS_SHARE, COST_SHARE = "works_share", "cost_share"


def money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def _month_index(day) -> int:
    day = getdate(day)
    return day.year * 12 + day.month - 1


def schedule(amount, months) -> list[Decimal]:
    """The monthly parts of `amount` over `months`: kopecks half up, the rounding difference goes to the last month."""
    months = int(months or 0)
    if months <= 0:
        return []
    amount = money(amount)
    part = (amount / months).quantize(CENT, rounding=ROUND_HALF_UP)
    parts = [part] * months
    parts[-1] = amount - part * (months - 1)
    return parts


def monthly_amount(amount, months) -> Decimal:
    parts = schedule(amount, months)
    return parts[0] if parts else Decimal(0)


def share_of_month(doc, month) -> Decimal:
    """The part of the Deferred Income `doc` (document or row) that belongs to the month `month`; 0 outside the schedule."""
    position = _month_index(month) - _month_index(get_first_day(getdate(doc.get("start_month"))))
    parts = schedule(doc.get("amount"), doc.get("months"))
    return parts[position] if 0 <= position < len(parts) else Decimal(0)


def deferred_for_month(organization, month) -> list:
    """The posted Deferred Income of the organization whose schedule covers the month (a month = its first day)."""
    first_day = get_first_day(getdate(month))
    rows = frappe.get_all(
        DEFERRED,
        filters={"organization": organization, "docstatus": 1, "start_month": ["<=", first_day]},
        fields=["name", "counterparty", "contract", "item", "income_expense_item", "amount", "months", "start_month"],
        order_by="start_month, name",
        ignore_permissions=True,
    )
    return [row for row in rows if share_of_month(row, first_day)]


def revenue_account(organization, item):
    """Account 703 / 70x of the service and its subconto (НГ)."""
    from beeone_app.ledger.resolver import account_for

    account = account_for("revenue", organization, obj=item).account
    return account, c.lenient(account, item_category=c.category(item))


def deferred_subconto(item_value) -> dict:
    return c.lenient(DEFERRED_ACCOUNT, income_expense_item=item_value)


def transfer_entries(organization, month) -> list[dict]:
    """ДМП-2 of the closing: Дт 69 Кт 703 for the share of the month of every Deferred Income that covers it."""
    first_day = get_first_day(getdate(month))
    entries = []
    for row in deferred_for_month(organization, first_day):
        account, subconto = revenue_account(organization, row.item)
        entries.append(
            {
                "account_dr": DEFERRED_ACCOUNT,
                "subconto_dr": deferred_subconto(row.income_expense_item),
                "account_cr": account,
                "subconto_cr": subconto,
                "amount": share_of_month(row, first_day),
                "content": f"Перенесення доходів майбутніх періодів: {row.name}",
            }
        )
    return entries


# ---------------------------------------------------------------- degree of completion (П(С)БО 15 п. 10, 11)


def completion_percent(done, total) -> Decimal:
    """The degree of completion in percent (4 decimals); `done` and `total` are the works (services) or the costs."""
    done, total = Decimal(str(done or 0)), Decimal(str(total or 0))
    if total <= 0:
        return Decimal(0)
    return (done * 100 / total).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def cumulative_revenue(contract_amount, percent) -> Decimal:
    return money(Decimal(str(contract_amount or 0)) * Decimal(str(percent or 0)) / 100)


def _act_net(act) -> Decimal:
    """The act without VAT in the accounting currency."""
    net = Decimal(0)
    for row in act.get("services") or []:
        total = c.d(c.field(row, "total"))
        vat = c.d(c.field(row, "vat_amount"))
        if total:
            net += total - vat
        elif act.get("amount_includes_vat"):
            net += c.d(c.field(row, "amount")) - vat
        else:
            net += c.d(c.field(row, "amount"))
    return c.base(act, net) if net > 0 else Decimal(0)


def _posted_recognitions(organization, contract, exclude=None) -> list[tuple]:
    filters = {"organization": organization, "contract": contract, "docstatus": 1}
    if exclude:
        filters["name"] = ["!=", exclude]
    rows = frappe.get_all(
        RECOGNITION, filters=filters, fields=["posting_date", "amount"], order_by="posting_date, posting_time, name", ignore_permissions=True
    )
    return [(getdate(row.posting_date), Decimal(str(row.amount or 0))) for row in rows]


def _posted_acts(organization, contract, exclude=None) -> list:
    filters = {"organization": organization, "contract": contract, "docstatus": 1}
    if exclude:
        filters["name"] = ["!=", exclude]
    names = frappe.get_all(ACT, filters=filters, pluck="name", ignore_permissions=True)
    return [frappe.get_doc(ACT, name) for name in names]


def _moment(doc) -> tuple:
    return (str(getdate(doc.get("posting_date"))), str(doc.get("posting_time") or ""), doc.get("name") or "")


def _absorption(recognitions, acts) -> dict:
    """{act name: the part of the act (without VAT) covered by the recognized revenue}: the acts go in the order of the moment,
    each covers what the revenue recognized up to its date still has free."""
    absorbed_total = Decimal(0)
    result = {}
    for act in sorted(acts, key=_moment):
        day = getdate(act.get("posting_date"))
        available = sum((amount for when, amount in recognitions if when <= day), Decimal(0)) - absorbed_total
        covered = min(_act_net(act), max(available, Decimal(0)))
        result[act.get("name")] = covered
        absorbed_total += covered
    return result


def absorbed_by_act(act) -> Decimal:
    """The part of the Service Act (without VAT, accounting currency) that the revenue of Revenue Recognition of its contract
    already covers; 0 for an act without contract or a contract without recognitions."""
    organization, contract = act.get("organization"), act.get("contract")
    if not (organization and contract):
        return Decimal(0)
    recognitions = _posted_recognitions(organization, contract)
    if not recognitions:
        return Decimal(0)
    acts = _posted_acts(organization, contract, exclude=act.get("name")) + [act]
    return _absorption(recognitions, acts).get(act.get("name"), Decimal(0))


def recognized_before(organization, contract, day, exclude=None) -> Decimal:
    """The revenue of the contract booked by the date: the posted recognitions plus the part of the acts they do not cover."""
    day = getdate(day)
    recognitions = [(when, amount) for when, amount in _posted_recognitions(organization, contract, exclude) if when <= day]
    acts = [act for act in _posted_acts(organization, contract) if getdate(act.posting_date) <= day]
    covered = _absorption(recognitions, acts)
    booked = sum((amount for _when, amount in recognitions), Decimal(0))
    for act in acts:
        booked += _act_net(act) - covered.get(act.name, Decimal(0))
    return money(booked)


# ---------------------------------------------------------------- rules


def _settlements(doc):
    account, subconto, currency = c.settlements(doc, doc.get("contract"), doc.get("counterparty"))
    return account, subconto


@rule("ДМП-1", DEFERRED, when=lambda ctx: c.d(ctx.doc.get("amount")) > 0)
def rule_dmp_1(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    account, subconto = _settlements(doc)
    return [
        {
            "dr": account,
            "dr_subconto": subconto,
            "cr": DEFERRED_ACCOUNT,
            "cr_subconto": deferred_subconto(doc.get("income_expense_item")),
            "amount": c.d(doc.get("amount")),
            "content": "Передоплата за послуги майбутніх періодів",
        }
    ]


@rule("ВД-1", RECOGNITION, when=lambda ctx: c.d(ctx.doc.get("amount")) > 0)
def rule_vd_1(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    account, subconto = _settlements(doc)
    revenue, revenue_subconto = revenue_account(doc.organization, doc.get("item"))
    return [
        {
            "dr": account,
            "dr_subconto": subconto,
            "cr": revenue,
            "cr_subconto": revenue_subconto,
            "amount": c.d(doc.get("amount")),
            "content": "Дохід за ступенем завершеності",
        }
    ]
