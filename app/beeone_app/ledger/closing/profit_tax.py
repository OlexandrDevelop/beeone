# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""«Розрахунок податку на прибуток» inside the closing step К4 (T-2865, docs/бухоблік/закриття-періоду.md, «К4»).

At the end of a quarter the step accrues, before the accounts 98 are closed to 791:
- the current tax: Дт 981 Кт 641 (the subaccount of the tax kind `income_tax`) — the cumulative tax of the year to the end
  of the quarter (line 15 of the report «Декларація з податку на прибуток», with its tax differences and the manual lines of
  the declaration of the period) less what 981 already has from 641 in the earlier months of the year;
- the deferred tax (П(С)БО 17 пп. 6–8): the movement of the temporary differences of the year (amortization, reserves,
  doubtful debts of the report «Податкові різниці») × the rate of the tax. Дт 17 Кт 981 increases the deferred tax asset,
  Дт 981 Кт 54 the liability; a decrease first reverses the opposite balance (п. 17: the asset and the liability of one
  tax authority are offset), Дт 54 Кт 981 / Дт 981 Кт 17.
The deferred tax is not accrued for the organization that reports under НП(С)БО 25 (the statement form «small» / «micro»
of the accounting parameters) and for the one that does not apply the tax differences (no temporary difference then).
The entries carry the rule code К4 of the step, so a repeated run replaces them.
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import add_days, get_first_day, getdate

from beeone_app.ledger.queries import balance, corr_turnover, turnover

RULE_CODE = "К4"
TAX_ACCOUNT, ASSET_ACCOUNT, LIABILITY_ACCOUNT, EXPENSE_ACCOUNT = "641", "17", "54", "981"
TAX_KIND = "income_tax"
FULL_FORM = "full"
CENT = Decimal("0.01")


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _money(value) -> Decimal:
    return _d(value).quantize(CENT, rounding=ROUND_HALF_UP)


def _entry(account_dr, account_cr, amount, content, **subconto) -> dict:
    entry = {"account_dr": account_dr, "account_cr": account_cr, "amount": amount, "content": content, "rule_code": RULE_CODE}
    entry.update(subconto)
    return entry


def is_quarter_end(period) -> bool:
    return getdate(period).month in (3, 6, 9, 12)


def is_payer(organization, on_date) -> bool:
    """A legal entity on the general tax system (the sole proprietors and the single tax payers have no profit tax)."""
    from beeone_app.ledger.policy import ledger_enabled_on
    from beeone_app.ledger.report.tax_differences_report.tax_differences_report import is_profit_tax_payer

    return (
        frappe.db.get_value("Organization", organization, "legal_entity_kind") == "legal_entity"
        and is_profit_tax_payer(organization, on_date)
        and ledger_enabled_on(organization, on_date)
    )


def defers_taxes(organization, on_date) -> bool:
    """Deferred taxes are kept by the organization with the full financial statements (not НП(С)БО 25)."""
    from beeone_app.ledger.policy import policy_on

    policy = policy_on(organization, on_date)
    return bool(policy) and (policy.get("statement_form") or FULL_FORM) == FULL_FORM


def _tax_account():
    code = frappe.db.get_value("Tax Kind", {"code": TAX_KIND}, ["name", "account"], as_dict=True)
    if not code:
        return TAX_ACCOUNT, {}
    return code.account or TAX_ACCOUNT, {"tax_kind": code.name}


def current_tax(organization, year, quarter_end, first_day, previous_end):
    """(cumulative tax of the year to the end of the quarter, already accrued to 981 from 641 before the month)."""
    from beeone_app.tax_reporting.report.profit_tax_return import profit_tax_return as report

    values, _remaining = report.calculate(
        frappe._dict(
            organization=organization, year=year, period_number=getdate(quarter_end).month // 3,
            periodicity="quarter", cumulative=1, report_type="original",
        )
    )
    accrued = Decimal(0)
    if previous_end >= first_day:
        for row in corr_turnover(organization, EXPENSE_ACCOUNT, first_day, previous_end):
            if str(row["corr_account"] or "").startswith(TAX_ACCOUNT):
                accrued += _d(row["debit"]) - _d(row["credit"])
    return _money(values["15"]), _money(accrued)


def deferred_movement(organization, first_day, quarter_end, rate):
    """The deferred tax movement of the year to the end of the quarter: + asset (deductible differences), − liability.

    The permanent differences (the manual kind) and the losses of the past years (their asset is not recognized without
    the profit forecast of П(С)БО 17 п. 8) are not temporary differences of the report and are left out."""
    from beeone_app.ledger.tax_differences import LOSS_KIND, MANUAL_KIND, kind_rows

    total = Decimal(0)
    for row in kind_rows(organization, first_day, quarter_end):
        if not row["indent"] and row["kind"] not in (LOSS_KIND, MANUAL_KIND):
            total += _d(row["adjustment"])
    return _money(total * _d(rate) / 100)


def _balance(organization, account, on_date) -> Decimal:
    return sum((_d(row["amount"]) for row in balance(organization, [account], on_date)), Decimal(0))


def deferred_entries(organization, first_day, quarter_end, previous_end, rate) -> list[dict]:
    from beeone_app.ledger.report.tax_differences_report.tax_differences_report import resolve_apply_differences

    if not resolve_apply_differences(organization, first_day, quarter_end):
        return []
    movement = deferred_movement(organization, first_day, quarter_end, rate)
    booked = Decimal(0)
    if previous_end >= first_day:
        for row in turnover(organization, [ASSET_ACCOUNT, LIABILITY_ACCOUNT], first_day, previous_end):
            sign = 1 if row["account"] == ASSET_ACCOUNT else -1
            booked += sign * (_d(row["debit"]) - _d(row["credit"]))
    delta = movement - _money(booked)
    if not delta:
        return []
    asset = max(_balance(organization, ASSET_ACCOUNT, previous_end), Decimal(0))
    liability = max(-_balance(organization, LIABILITY_ACCOUNT, previous_end), Decimal(0))
    entries = []
    if delta > 0:
        # an increase of the asset first reverses the liability
        reverse = min(delta, liability)
        if reverse:
            entries.append(_entry(LIABILITY_ACCOUNT, EXPENSE_ACCOUNT, reverse, "Зменшення відстрочених податкових зобов'язань"))
        if delta - reverse:
            entries.append(_entry(ASSET_ACCOUNT, EXPENSE_ACCOUNT, delta - reverse, "Відстрочені податкові активи"))
    else:
        delta = -delta
        reverse = min(delta, asset)
        if reverse:
            entries.append(_entry(EXPENSE_ACCOUNT, ASSET_ACCOUNT, reverse, "Зменшення відстрочених податкових активів"))
        if delta - reverse:
            entries.append(_entry(EXPENSE_ACCOUNT, LIABILITY_ACCOUNT, delta - reverse, "Відстрочені податкові зобов'язання"))
    return entries


def build_entries(doc) -> tuple[list[dict], list[str]]:
    """(entries, messages) of the tax accrual of the month of the closing; empty outside the quarter ends and for a
    payer that has no profit tax. The entries of К4 of the document must not be in the register yet."""
    from beeone_app.company.tax_parameters import tax_parameter

    first_month = getdate(get_first_day(getdate(doc.period)))
    quarter_end = getdate(frappe.utils.get_last_day(first_month))
    if not is_quarter_end(first_month) or not is_payer(doc.organization, quarter_end):
        return [], []
    rate = tax_parameter("profit_tax_rate", doc.organization, quarter_end)
    if rate is None:
        return [], [frappe._("Ставку податку на прибуток не задано: податок на прибуток не нараховано")]
    first_day = date(quarter_end.year, 1, 1)
    previous_end = add_days(first_month, -1)
    entries = []
    tax, accrued = current_tax(doc.organization, quarter_end.year, quarter_end, first_day, previous_end)
    account, subconto = _tax_account()
    delta = tax - accrued
    if delta > 0:
        entries.append(_entry(EXPENSE_ACCOUNT, account, delta, "Податок на прибуток", **({"subconto_cr": subconto} if subconto else {})))
    elif delta < 0:
        entries.append(_entry(account, EXPENSE_ACCOUNT, -delta, "Коригування податку на прибуток", **({"subconto_dr": subconto} if subconto else {})))
    if defers_taxes(doc.organization, quarter_end):
        entries += deferred_entries(doc.organization, first_day, quarter_end, previous_end, rate)
    return entries, []
