# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Print form «Довідка-розрахунок закриття періоду» (`closing_statement`) of Ledger Period Closing (BUH-119).

Source of truth: docs/бухоблік/закриття-періоду.md, "Друковані форми". Always Ukrainian: the texts are Ukrainian
literals, so the form does not depend on the user's language or the translation switch.
"""

from decimal import Decimal

import frappe
from frappe.utils import flt, formatdate, get_last_day, getdate
from frappe.desk.search import get_link_title

from beeone_app.company.currency_rates import get_rate
from beeone_app.ledger.chart import LEDGER_ENTRY
from beeone_app.ledger.closing import STEP_CODES, STEPS
from beeone_app.ledger.closing.step_k2 import ACCOUNTS as K2_ACCOUNTS, _format_rate
from beeone_app.ledger.queries import entry_balances

SLOTS = (1, 2, 3)
RESULT_STEPS = ("close_income_expense", "close_result")
RESULT_ACCOUNTS = ("791", "792", "793")

LABELS = {
    "organization": "Організація",
    "period": "Місяць",
    "state": "Стан",
    "entries_count": "Проводок",
    "entries_amount": "Сума проводок",
    "message": "Повідомлення",
    "no_entries": "Проводок немає",
    "debit": "Дебет",
    "credit": "Кредит",
    "amount": "Сума",
    "content": "Зміст",
    "currency": "Валюта",
    "currency_balance": "Сальдо у валюті",
    "rate": "Курс",
    "difference": "Різниця",
    "result": "Фінансовий результат за місяць",
    "profit": "прибуток",
    "loss": "збиток",
    "executor": "Виконавець",
    "chief_accountant": "Головний бухгалтер",
    "not_posted": "Не проведено",
}
STEP_TITLES = {
    "check": "Перевірка",
    "cost_adjustment": "Коригування собівартості",
    "fx_revaluation": "Курсові різниці",
    "production_costs": "Розподіл виробничих витрат",
    "close_income_expense": "Закриття доходів і витрат",
    "close_result": "Закриття рахунку 79",
}
STATE_TITLES = {
    "pending": "Не виконано",
    "done": "Виконано",
    "warning": "Виконано з попередженнями",
    "error": "Помилка",
    "skipped": "Не потрібен",
}
MONTHS_UK = (
    "січень", "лютий", "березень", "квітень", "травень", "червень",
    "липень", "серпень", "вересень", "жовтень", "листопад", "грудень",
)


def money(value):
    """1000 -> '1 000,00'; thousands separated by a space (FND-009 format)."""
    return f"{flt(value):,.2f}".replace(",", " ").replace(".", ",")


def month_label(month):
    month = getdate(month)
    return f"{MONTHS_UK[month.month - 1]} {month.year}"


def side_text(row, side):
    """Account code, then the subconto titles in slot order (empty ones skipped), joined by '; '."""
    parts = [row.get(f"account_{side}") or ""]
    for slot in SLOTS:
        value = row.get(f"subconto_{side}_{slot}")
        if not value:
            continue
        doctype = row.get(f"subconto_{side}_doctype_{slot}")
        parts.append((get_link_title(doctype, value) if doctype else None) or value)
    return "; ".join(p for p in parts if p)


def _entry_rows(doc):
    fields = ["rule_code", "account_dr", "account_cr", "amount", "content", "currency_dr", "currency_cr"]
    for side in ("dr", "cr"):
        for slot in SLOTS:
            fields += [f"subconto_{side}_{slot}", f"subconto_{side}_doctype_{slot}"]
    return frappe.get_all(
        LEDGER_ENTRY,
        filters={"registrar_type": doc.doctype, "registrar": doc.name},
        fields=fields,
        order_by="line_no",
    )


def _subs(row, side):
    return tuple(row.get(f"subconto_{side}_{slot}") for slot in SLOTS if row.get(f"subconto_{side}_{slot}"))


def _revalued(account):
    """An account of К2 or its subaccount (3722, 6852 …, T-2557)."""
    return bool(account) and (account in K2_ACCOUNTS or account[:-1] in K2_ACCOUNTS)


def _k2_details(doc, rows):
    """Currency, the balance in the currency, the rate and the difference of every revaluation entry of К2."""
    last_day = getdate(get_last_day(getdate(doc.period)))
    accounts = sorted({r.account_dr for r in rows if _revalued(r.account_dr)} | {r.account_cr for r in rows if _revalued(r.account_cr)})
    balances = entry_balances(doc.organization, accounts, last_day) if accounts else []
    details = []
    for row in rows:
        # the revalued account is on the debit side for a gain and on the credit side for a loss
        side = "dr" if _revalued(row.account_dr) else "cr"
        account = row.get(f"account_{side}")
        currency = row.get(f"currency_{side}")
        difference = flt(row.amount) if side == "dr" else -flt(row.amount)
        subs = _subs(row, side)
        balance = next(
            (
                b for b in balances
                if b["account"] == account and b.get("currency") == currency
                and tuple(s for s in b["subs"] if s) == subs
            ),
            None,
        )
        found = get_rate(currency, last_day) if currency else None
        details.append(
            frappe._dict(
                account=account,
                currency=currency or "",
                currency_balance=money(balance["currency_amount"]) if balance else "",
                rate=_format_rate(found["rate"]) if found else "",
                difference=money(difference),
            )
        )
    return details


def _financial_result(rows):
    """Credit minus debit of the accounts 791–793 over the entries of К4 (before the transfer to 441/442 by К5)."""
    credit = sum((Decimal(str(r.amount or 0)) for r in rows if r.account_cr in RESULT_ACCOUNTS), Decimal(0))
    debit = sum((Decimal(str(r.amount or 0)) for r in rows if r.account_dr in RESULT_ACCOUNTS), Decimal(0))
    return credit - debit


def responsible_name(organization, kind, date):
    """Person of the responsible kind valid on the date (latest `valid_from` not after it), else ''."""
    rows = frappe.get_all(
        "Responsible Person",
        filters={"organization": organization, "responsible_kind": kind, "deletion_mark": 0, "valid_from": ("<=", date)},
        fields=["person_name", "employee"],
        order_by="valid_from desc, creation desc",
        limit=1,
    )
    if not rows:
        return ""
    return rows[0].person_name or (
        frappe.db.get_value("Employee", rows[0].employee, "title") if rows[0].employee else ""
    ) or ""


def _executor(doc):
    if doc.responsible:
        return get_link_title("Employee", doc.responsible) or doc.responsible
    return frappe.db.get_value("User", doc.owner, "full_name") or doc.owner or ""


@frappe.whitelist()
def get_print_context(name):
    """Everything the template shows, in Ukrainian whatever the user's language is."""
    doc = frappe.get_doc("Ledger Period Closing", name)
    doc.check_permission("print")

    entries = _entry_rows(doc)
    k4_rows = [r for r in entries if r.rule_code == STEP_CODES["close_income_expense"]]
    result = _financial_result(k4_rows)
    steps_by_name = {row.step: row for row in doc.steps}

    blocks = []
    for step in STEPS:
        row = steps_by_name.get(step)
        code = STEP_CODES[step]
        step_entries = [r for r in entries if r.rule_code == code]
        block = frappe._dict(
            code=code,
            title=STEP_TITLES[step],
            state=STATE_TITLES.get(row.state if row else "pending", ""),
            entries_count=(row.entries_count if row else 0) or 0,
            entries_amount=money(row.entries_amount if row else 0),
            messages=[m for m in ((row.message if row else "") or "").split("\n") if m],
            rows=[
                frappe._dict(
                    idx=i,
                    debit=side_text(r, "dr"),
                    credit=side_text(r, "cr"),
                    amount=money(r.amount),
                    content=r.content or "",
                )
                for i, r in enumerate(step_entries, 1)
            ],
            currency_rows=_k2_details(doc, step_entries) if step == "fx_revaluation" else [],
            result=None,
        )
        if step in RESULT_STEPS:
            block.result = frappe._dict(
                amount=money(abs(result)),
                kind=LABELS["profit"] if result > 0 else LABELS["loss"] if result < 0 else "",
            )
        blocks.append(block)

    return frappe._dict(
        title=f"Довідка-розрахунок закриття періоду № {doc.get('number') or doc.name} від {formatdate(doc.posting_date, 'dd.mm.yyyy')}",
        labels=frappe._dict(LABELS),
        organization=get_link_title("Organization", doc.organization) or doc.organization,
        period=month_label(doc.period),
        state=STATE_TITLES.get(doc.closing_state or "pending", ""),
        blocks=blocks,
        executor=_executor(doc),
        chief_accountant=responsible_name(doc.organization, "chief_accountant", getdate(doc.posting_date)),
        watermark=LABELS["not_posted"] if doc.docstatus != 1 else "",
    )
