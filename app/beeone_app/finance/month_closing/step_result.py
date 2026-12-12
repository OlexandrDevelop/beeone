# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Month closing step «Фінансовий результат» (А7): the register «Фінансовий результат» and the entries УП-ЗМ-5…7.

The income and the expense of the month of the organization are grouped by (business line, result group); the group of
a row comes from the kind and the class of its item (`result_group_of`); the expense of the indirect items written by the
closing itself (the distribution) is `allocated_expense`. The entries close «Доходи» (60) and «Витрати» (70) into
«Фінансовий результат» (80) by the business lines (УП-ЗМ-5, УП-ЗМ-6) and the result into «Нерозподілений прибуток» (50.2,
УП-ЗМ-7).
"""

from collections import defaultdict
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import get_last_day

from beeone_app.finance.enums import result_group_of
from beeone_app.finance.month_closing import FINANCIAL_RESULT, StepResult, d, entry, money, write_entries, write_rows


def _rows(doc) -> list[dict]:
    return frappe.db.sql(
        """select ie.business_line, ie.department, ie.income_expense_item as item, item.item_kind, item.expense_class,
        item.predefined_id, (ie.registrar_type = 'Month Closing' and item.expense_class = 'indirect') as allocated,
        sum(ie.income) as income, sum(ie.expense) as expense
        from `tabIncome Expense` ie join `tabIncome Expense Item` item on item.name = ie.income_expense_item
        where ie.organization = %(organization)s and ie.posting_date between %(start)s and %(end)s
        group by ie.business_line, ie.department, ie.income_expense_item, item.item_kind, item.expense_class,
        item.predefined_id, (ie.registrar_type = 'Month Closing' and item.expense_class = 'indirect')""",
        {"organization": doc.organization, "start": doc.period_month, "end": get_last_day(doc.period_month)},
        as_dict=True,
    )


def _ledger_by_registrar(doc) -> dict:
    """Turnover of the accounts 60 (credit − debit) and 70 (debit − credit) of the management ledger by registrar,
    without the entries УП-ЗМ-5…7 of the closing itself (they close 60/70, so they are not the result)."""
    rows = frappe.db.sql(
        """select e.registrar_type, e.registrar,
        sum(case when e.credit_account = '60' or e.credit_account like '60.%%' then e.amount else 0 end)
        - sum(case when e.debit_account = '60' or e.debit_account like '60.%%' then e.amount else 0 end) as income,
        sum(case when e.debit_account = '70' or e.debit_account like '70.%%' then e.amount else 0 end)
        - sum(case when e.credit_account = '70' or e.credit_account like '70.%%' then e.amount else 0 end) as expense
        from `tabManagement Entry` e
        where e.organization = %(organization)s and e.posting_date between %(start)s and %(end)s
        and not (e.registrar_type = 'Month Closing' and (e.content like 'УП-ЗМ-5%%' or e.content like 'УП-ЗМ-6%%'
        or e.content like 'УП-ЗМ-7%%'))
        group by e.registrar_type, e.registrar""",
        {"organization": doc.organization, "start": doc.period_month, "end": get_last_day(doc.period_month)},
        as_dict=True,
    )
    return {(row.registrar_type, row.registrar): [d(row.income), d(row.expense)] for row in rows}


def _register_by_registrar(doc) -> dict:
    rows = frappe.db.sql(
        """select ie.registrar_type, ie.registrar, sum(ie.income) as income, sum(ie.expense) as expense
        from `tabIncome Expense` ie
        where ie.organization = %(organization)s and ie.posting_date between %(start)s and %(end)s
        group by ie.registrar_type, ie.registrar""",
        {"organization": doc.organization, "start": doc.period_month, "end": get_last_day(doc.period_month)},
        as_dict=True,
    )
    return {(row.registrar_type, row.registrar): [d(row.income), d(row.expense)] for row in rows}


def check_ledger_matches_register(doc) -> None:
    """Stop the closing if the turnover of 60/70 of «Управлінський» differs from the income and the expense of
    «Доходи і витрати» of the month by more than 0.01; the message lists the registrars that gave the difference."""
    ledger, register = _ledger_by_registrar(doc), _register_by_registrar(doc)
    tolerance = Decimal("0.01")
    total = [sum((v[i] for v in ledger.values()), Decimal(0)) - sum((v[i] for v in register.values()), Decimal(0)) for i in (0, 1)]
    if abs(total[0]) <= tolerance and abs(total[1]) <= tolerance:
        return
    lines = []
    for key in sorted(set(ledger) | set(register), key=lambda k: (str(k[0]), str(k[1]))):
        have, want = ledger.get(key, [Decimal(0), Decimal(0)]), register.get(key, [Decimal(0), Decimal(0)])
        income, expense = have[0] - want[0], have[1] - want[1]
        if abs(income) > tolerance or abs(expense) > tolerance:
            lines.append(
                _("{0} {1}: доходи {2:+,.2f}, витрати {3:+,.2f}").format(key[0] or "—", key[1] or "—", money(income), money(expense))
            )
    frappe.throw(
        _(
            "Обороти рахунків 60 і 70 в «Управлінському» не збігаються з доходами і витратами «Доходів і витрат» за місяць "
            "(різниця: доходи {0:+,.2f}, витрати {1:+,.2f}). Реєстратори з розходженням (різниця «Управлінський» мінус «Доходи і витрати»):"
        ).format(money(total[0]), money(total[1]))
        + "<br>"
        + "<br>".join(lines[:50])
        + (("<br>" + _("… і ще {0}").format(len(lines) - 50)) if len(lines) > 50 else "")
    )


def run_result(doc) -> StepResult:
    check_ledger_matches_register(doc)
    rows = _rows(doc)
    groups = defaultdict(lambda: [Decimal(0), Decimal(0)])
    by_item = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for row in rows:
        group = result_group_of(row.item_kind, row.expense_class, row.predefined_id, bool(row.allocated))
        groups[(row.business_line, group)][0] += d(row.income)
        groups[(row.business_line, group)][1] += d(row.expense)
        by_item[(row.business_line, row.department, row.item)][0] += d(row.income)
        by_item[(row.business_line, row.department, row.item)][1] += d(row.expense)

    register = []
    for (line, group), (income, expense) in sorted(groups.items(), key=lambda pair: (str(pair[0][0]), pair[0][1])):
        if not income and not expense:
            continue
        register.append(
            {
                "organization": doc.organization, "business_line": line, "item_group": group, "income": money(income),
                "expense": money(expense), "result": money(income - expense), "direction": "receipt" if income >= expense else "expense",
            }
        )
    # the final control: the result of the register equals income − expense of the register of income and expense
    total_income, total_expense = sum(d(row["income"]) for row in register), sum(d(row["expense"]) for row in register)
    if abs(sum(d(row["result"]) for row in register) - (total_income - total_expense)) > Decimal("0.01"):
        frappe.throw(_("Фінансовий результат не збігається з регістром доходів і витрат"))

    entries, profit = [], defaultdict(Decimal)
    for (line, department, item), (income, expense) in sorted(by_item.items(), key=lambda pair: tuple(str(v) for v in pair[0])):
        entries.append(entry("УП-ЗМ-5", _("Фінансовий результат"), doc.organization, "60", "80", income, (item, line), (line,)))
        entries.append(entry("УП-ЗМ-6", _("Фінансовий результат"), doc.organization, "80", "70", expense, (line,), (item, line, department)))
        profit[line] += income - expense
    for line, amount in sorted(profit.items(), key=lambda pair: str(pair[0])):
        entries.append(entry("УП-ЗМ-7", _("Результат у капітал"), doc.organization, "80", "50.2", amount, (line,), ()))
    count = write_rows(doc, "financial_result", FINANCIAL_RESULT, register)
    count += write_entries(doc, "financial_result", [row for row in entries if row])
    result = total_income - total_expense
    return StepResult("done", [_("Фінансовий результат: {0}").format(f"{money(result):,.2f}")], count, money(result))
