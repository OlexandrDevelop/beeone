# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Print form «Довідка-розрахунок відсотків» (`interest_statement`) of Loan Interest Accrual (GRO-344).

Source of truth: docs/гроші/нарахування-відсотків-за-кредитами.md, "Друковані форми". Always Ukrainian: the texts are
Ukrainian literals, so the form does not depend on the user's language or the translation switch.
"""

import frappe
from frappe.utils import flt, formatdate, get_first_day, get_last_day, getdate
from frappe.desk.search import get_link_title

from beeone_app.company.settings import get_setting
from beeone_app.ledger.print_format.closing_statement.closing_statement import money, responsible_name
from beeone_app.money.loans import daily_principal

LABELS = {
    "organization": "Організація",
    "period": "Період",
    "comment": "Коментар",
    "loan": "Кредит",
    "date": "Дата",
    "balance": "Залишок",
    "days": "Днів",
    "rate": "Ставка, % річних",
    "amount": "Сума відсотків",
    "amount_uah": "Сума, грн",
    "total": "Разом",
    "chief_accountant": "Головний бухгалтер",
    "executor": "Виконавець",
    "not_posted": "Не проведено",
}


def balance_runs(loan, first, last):
    """Principal balance by days of the month as runs of equal balance: [(first day, balance, days)]; zero runs skipped."""
    runs = []
    for day, balance in daily_principal(loan, first, last):
        balance = flt(balance, 2)
        if runs and runs[-1][1] == balance:
            runs[-1][2] += 1
        else:
            runs.append([day, balance, 1])
    return [(day, balance, days) for day, balance, days in runs if balance]


@frappe.whitelist()
def get_print_context(name):
    """Everything the template shows, in Ukrainian whatever the user's language is."""
    doc = frappe.get_doc("Loan Interest Accrual", name)
    doc.check_permission("print")
    day = getdate(doc.posting_date)
    first, last = get_first_day(day), get_last_day(day)
    loans = []
    for row in doc.loans:
        loan_title = get_link_title("Loan", row.loan) or row.loan
        currency = frappe.db.get_value("Loan", row.loan, "currency") or ""
        runs = [
            frappe._dict(date=formatdate(d, "dd.mm.yyyy"), balance=money(b), days=n)
            for d, b, n in balance_runs(row.loan, first, last)
        ]
        loans.append(
            frappe._dict(
                title=f"{LABELS['loan']}: {loan_title}" + (f" ({currency})" if currency else ""),
                runs=runs,
                rate=f"{flt(row.annual_rate, 4):,.4f}".replace(",", "\u00a0").replace(".", ","),
                amount=money(row.amount_currency),
                amount_uah=money(row.amount),
                show_uah=bool(currency) and currency != get_setting("accounting_currency"),
            )
        )
    return frappe._dict(
        title=f"Довідка-розрахунок відсотків № {doc.get('number') or doc.name} від {formatdate(day, 'dd.mm.yyyy')}",
        labels=LABELS,
        watermark="" if doc.docstatus == 1 else LABELS["not_posted"],
        organization=get_link_title("Organization", doc.organization) or doc.organization,
        period=f"{formatdate(first, 'dd.mm.yyyy')} — {formatdate(last, 'dd.mm.yyyy')}",
        comment=doc.comment or "",
        loans=loans,
        total_amount=money(doc.total_amount or sum(flt(r.amount) for r in doc.loans)),
        chief_accountant=responsible_name(doc.organization, "chief_accountant", day),
        executor=frappe.utils.get_fullname(frappe.session.user) or "",
    )
