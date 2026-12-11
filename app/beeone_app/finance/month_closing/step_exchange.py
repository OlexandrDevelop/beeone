# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Month closing step «Курсові різниці» (А4): the revaluation of the monetary balances in a currency.

The rate is the rate of the last day of the month (`rate / multiplicity`). For a position `new = round(amount_currency × R, 2)`,
`diff = new − amount`. The adjustment is a row of the register of the position with `amount` = diff and
`amount_currency` = 0 (registrar the closing); the turnover goes to «Доходи і витрати» by the items `exchange_gain` /
`exchange_loss` and to «Управлінський» (УП-ЗМ-3 for the assets, УП-ЗМ-4 for the liabilities). Positions: the cash, the debt of
the customers (assets) and the debt to the suppliers (liabilities); the advances are not monetary.
"""

import frappe
from frappe import _
from frappe.utils import get_last_day

from beeone_app.finance.data.business_lines import get_predefined
from beeone_app.finance.month_closing import (
    CASH, CUSTOMER_SETTLEMENTS, DOCTYPE, INCOME_EXPENSE, SUPPLIER_SETTLEMENTS, StepResult, d, entry, money, predefined_item,
    write_entries, write_rows,
)


def _rate(currency, day):
    from beeone_app.sales.doctype.customer_order import pricing

    rate, multiplicity = pricing._currency_rate(currency, day)
    return rate / multiplicity


def _positions(doc, register, columns, where="") -> list:
    """[(dimension values, amount_currency, amount)] of the balances at the end of the month, not zero in currency or in hryvnia.

    A position paid in full in the currency with a hryvnia remainder is revalued to zero: its remainder is a difference (T-2817).
    """
    rows = frappe.db.sql(
        f"""select {', '.join(columns)}, sum(amount_currency), sum(amount) from `tab{register}`
        where organization = %(organization)s and posting_date <= %(end)s {where}
        group by {', '.join(columns)} having sum(amount_currency) != 0 or sum(amount) != 0""",
        {"organization": doc.organization, "end": get_last_day(doc.period_month)},
    )
    return [(dict(zip(columns, row[:-2])), d(row[-2]), d(row[-1])) for row in rows]


def _differences(doc, positions, currency_of):
    """[(dimensions, diff)] for the positions in a currency other than the accounting one."""
    from beeone_app.company.settings import get_setting

    accounting, end, result = get_setting("accounting_currency"), get_last_day(doc.period_month), []
    for dimensions, currency_amount, amount in positions:
        currency = currency_of(dimensions)
        if not currency or currency == accounting:
            continue
        diff = d(money(currency_amount * _rate(currency, end))) - amount
        if diff:
            result.append((dimensions, diff))
    return result


def _turnover(doc, diff, asset, base):
    """(income row or expense row, rule) of the difference of a position."""
    gain = diff > 0 if asset else diff < 0
    item = predefined_item("exchange_gain" if gain else "exchange_loss")
    row = {**base, "income_expense_item": item, "income" if gain else "expense": money(abs(diff))}
    row["direction"] = "receipt" if gain else "expense"
    return row, gain


def run_exchange(doc) -> StepResult:
    line = get_predefined("main_activity")
    base = {"organization": doc.organization, "business_line": line}
    cash, customers, suppliers, income, entries = [], [], [], [], []
    total_gain = total_loss = 0
    sides = []

    cash_positions = _positions(doc, CASH, ["cash_kind", "cash_account_type", "cash_account", "currency"])
    for dimensions, diff in _differences(doc, cash_positions, lambda dims: dims["currency"]):
        cash.append(
            {"organization": doc.organization, **dimensions, "amount_currency": 0, "amount": money(diff),
             "direction": "receipt" if diff > 0 else "expense"}
        )
        sides.append((diff, True, "10.1" if dimensions["cash_kind"] == "cash" else "10.2", [dimensions["cash_account"]]))

    contract_currency = lambda dims: frappe.db.get_value("Counterparty Contract", dims["contract"], "settlement_currency")  # noqa: E731
    for register, target, asset, account_code in (
        (CUSTOMER_SETTLEMENTS, customers, True, "30.1"),
        (SUPPLIER_SETTLEMENTS, suppliers, False, "31.1"),
    ):
        positions = _positions(doc, register, ["counterparty", "contract"], "and settlement_type = 'debt'")
        for dimensions, diff in _differences(doc, positions, contract_currency):
            target.append(
                {"organization": doc.organization, **dimensions, "settlement_document_type": DOCTYPE,
                 "settlement_document": doc.name, "settlement_type": "debt", "amount_currency": 0, "amount": money(diff),
                 "direction": "receipt" if diff > 0 else "expense"}
            )
            sides.append((diff, asset, account_code, [dimensions["counterparty"], dimensions["contract"], (DOCTYPE, doc.name)]))

    for diff, asset, account_code, subconto in sides:
        row, gain = _turnover(doc, diff, asset, base)
        income.append(row)
        gain_item, loss_item = predefined_item("exchange_gain"), predefined_item("exchange_loss")
        result_subconto = ((gain_item if gain else loss_item), line) if gain else ((loss_item), line, None)
        text = _("Курсові різниці")
        if asset and gain:
            entries.append(entry("УП-ЗМ-3", text, doc.organization, account_code, "60", abs(diff), subconto, result_subconto))
        elif asset:
            entries.append(entry("УП-ЗМ-3", text, doc.organization, "70", account_code, abs(diff), result_subconto, subconto))
        elif gain:
            entries.append(entry("УП-ЗМ-4", text, doc.organization, account_code, "60", abs(diff), subconto, result_subconto))
        else:
            entries.append(entry("УП-ЗМ-4", text, doc.organization, "70", account_code, abs(diff), result_subconto, subconto))
        total_gain += abs(diff) if gain else 0
        total_loss += 0 if gain else abs(diff)

    count = write_rows(doc, "exchange_differences", CASH, cash)
    count += write_rows(doc, "exchange_differences", CUSTOMER_SETTLEMENTS, customers)
    count += write_rows(doc, "exchange_differences", SUPPLIER_SETTLEMENTS, suppliers)
    count += write_rows(doc, "exchange_differences", INCOME_EXPENSE, income)
    count += write_entries(doc, "exchange_differences", [row for row in entries if row])
    return StepResult(
        "done", [_("Курсові різниці: дохід {0}, витрата {1}").format(f"{total_gain:,.2f}", f"{total_loss:,.2f}")], count,
        money(total_gain + total_loss),
    )
