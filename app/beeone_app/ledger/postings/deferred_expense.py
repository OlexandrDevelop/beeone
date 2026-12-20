# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Expenses of the future periods on 39 (T-2868): the reference, the checks of the documents and the monthly writeoff.

Source of truth: docs/бухоблік/витрати-майбутніх-періодів.md (П(С)БО 16 п. 6–7, П(С)БО 16 «Витрати»).

- A row of «Витрати» of Purchase Receipt (ПН-2) and a row of Ledger Operation with the debit 39 take the element of the
  reference «Витрати майбутніх періодів» (`deferred_expense`); ПН-2 then posts Дт 39 (СДВ) instead of the expense account.
- The schedule is even: the amount of the element over `months` months from the month of `start_date`; the kopecks are kept by
  the cumulative rounding (the last month brings the whole amount out). Month k writes `round(amount·k/n) − round(amount·(k−1)/n)`.
- The closing writes for the month (rule «К2в», inside the step К2, so that К3 and К4 see the expense): Дт expense account (СДВ,
  П = підрозділ елемента) Кт 39 (СДВ). An element that a document put on 39 only after its first month writes the whole
  elapsed part in the first closing after the document (the earlier months are closed).
- Special wear keeps its own way through 39 (special_wear.py, СО-2…СО-6): not touched.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import add_months, get_first_day, getdate

from beeone_app.ledger.postings import common as c

DOCTYPE = "Deferred Expense"
ACCOUNT = "39"
RULE_CODE = "К2в"
RECEIPT_ROW, OPERATION_ROW = "Purchase Receipt Expense", "Ledger Operation Entry"
CENT = Decimal("0.01")


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def cumulative(amount, months: int, k: int) -> Decimal:
    """The part of `amount` written off after the month number k (1…months) of the schedule."""
    if k <= 0:
        return Decimal(0)
    if k >= months:
        return _money(amount)
    return _money(Decimal(str(amount)) * k / months)


def month_index(start_date, month) -> int:
    """The number (from 1) of the month in the schedule that starts in the month of `start_date`; ≤ 0 before it."""
    start, month = get_first_day(getdate(start_date)), get_first_day(getdate(month))
    return (month.year - start.year) * 12 + month.month - start.month + 1


def schedule(element, amount=None) -> list[tuple]:
    """[(first day of the month, amount)] of the element, the sum is `amount` (default: the amount of the element)."""
    start = get_first_day(getdate(element.start_date))
    months = int(element.months)
    amount = element.amount if amount is None else amount
    return [
        (add_months(start, k - 1), cumulative(amount, months, k) - cumulative(amount, months, k - 1))
        for k in range(1, months + 1)
    ]


def sources(name, until=None) -> list[dict]:
    """The posted documents that put the element on 39: [{doctype, name, date, amount}], by the date."""
    found = []
    for row_doctype, parenttype, amount_field in ((RECEIPT_ROW, "Purchase Receipt", "amount"), (OPERATION_ROW, "Ledger Operation", "amount")):
        rows = frappe.get_all(
            row_doctype, filters={"deferred_expense": name, "parenttype": parenttype}, fields=["parent", amount_field]
        )
        for row in rows:
            parent = frappe.db.get_value(parenttype, row.parent, ["docstatus", "posting_date"], as_dict=True)
            if not parent or parent.docstatus != 1:
                continue
            if until and getdate(parent.posting_date) > getdate(until):
                continue
            found.append({"doctype": parenttype, "name": row.parent, "date": getdate(parent.posting_date), "amount": row.get(amount_field)})
    return sorted(found, key=lambda s: (s["date"], s["name"]))


def book_amount(element, posted) -> Decimal:
    """T-3035: the amount of the element on 39 in the accounting currency — the base of the schedule.

    The amount of the element is in the currency of the document (the check of the row compares it with the row), but the debit of
    39 is in hryvnias (rate of the document, НП(С)БО 21 п. 6; the rounding difference of ПН goes to the largest row). The writeoff
    must take out exactly what stands on 39, so the schedule runs over the sum of the posted debits of the element (П(С)БО 16 п. 7:
    the whole cost is recognised as expenses by the end of the term). Without a posted debit the amount of the element is used.
    """
    nominal = _money(element.amount)
    total = Decimal(0)
    for source in posted:
        debits = frappe.get_all(
            "Ledger Entry",
            filters={"registrar_type": source["doctype"], "registrar": source["name"], "account_dr": ACCOUNT},
            or_filters=[{f"subconto_dr_{i}": element.income_expense_item} for i in (1, 2, 3)],
            fields=["amount", "currency_amount_cr", "line_no"],
            order_by="line_no",
        )
        if not debits:
            return nominal
        # several rows of the document may hit 39 with the same item: take the one nearest to the amount of the element
        # (by the currency amount of the settlements credit when there is one, else by the amount in hryvnias)
        def distance(row):
            reference = row.currency_amount_cr if row.currency_amount_cr else row.amount
            return abs(_money(reference) - nominal)

        total += _money(min(debits, key=distance).amount)
    return total or nominal


# ---------------------------------------------------------------- checks of the documents


def check_element(doc, element_name, amount, *, number=None, own_row=None):
    """The element of a row of a document that puts the expenses on 39: the organization, the amount, one document only.

    Returns the element. `amount` is the amount of the row (without VAT for a payer).
    """
    prefix = _("Рядок {0}: ").format(number) if number else ""
    element = frappe.db.get_value(
        DOCTYPE, element_name, ["name", "organization", "amount", "start_date", "months", "income_expense_item", "expense_account", "department"], as_dict=True
    )
    if not element:
        frappe.throw(prefix + _("Витрати майбутніх періодів {0} не знайдено").format(element_name))
    if element.organization != doc.organization:
        frappe.throw(prefix + _("Витрати майбутніх періодів {0} належать іншій організації").format(element_name))
    if _money(amount) != _money(element.amount):
        frappe.throw(
            prefix
            + _("Сума {0} не збігається із сумою витрат майбутніх періодів {1} ({2})").format(_money(amount), element_name, _money(element.amount))
        )
    other = [s for s in sources(element_name) if not (s["doctype"] == doc.doctype and s["name"] == doc.name)]
    if other:
        frappe.throw(prefix + _("Витрати майбутніх періодів {0} уже віднесено на рахунок 39 документом {1}").format(element_name, other[0]["name"]))
    return element


def check_operation(doc) -> None:
    """Rows of Ledger Operation that name an element: the debit is 39, the amount is the one of the element."""
    for row in doc.get("entries") or []:
        name = row.get("deferred_expense")
        if not name:
            continue
        if row.get("account_dr") != ACCOUNT:
            frappe.throw(_("Рядок {0}: витрати майбутніх періодів відносять лише на дебет рахунку 39").format(row.idx))
        check_element(doc, name, row.amount, number=row.idx)


# ---------------------------------------------------------------- posting of the receipt


def receipt_debit(doc, row, amount) -> tuple[str, dict] | None:
    """(account, subconto) of the debit of ПН-2 for a row with an element, or None for an ordinary expense row."""
    name = c.field(row, "deferred_expense")
    if not name:
        return None
    element = check_element(doc, name, amount, number=row.get("idx"))
    return ACCOUNT, c.lenient(ACCOUNT, income_expense_item=element.income_expense_item)


# ---------------------------------------------------------------- closing


def _expense(doc, element) -> tuple[str, dict]:
    account = c.expense_account(doc, element.income_expense_item, {"expense_account": element.expense_account})
    return account, c.lenient(account, income_expense_item=element.income_expense_item, department=element.department)


def build_entries(doc, first_day, last_day) -> list[dict]:
    """The writeoff of the month of the closing document: Дт expense Кт 39 for every element that is on 39 by the end of it."""
    elements = frappe.get_all(
        DOCTYPE,
        filters={"organization": doc.organization, "start_date": ["<=", last_day]},
        fields=["name", "title", "amount", "start_date", "months", "income_expense_item", "expense_account", "department"],
        order_by="start_date, creation",
    )
    entries = []
    for element in elements:
        posted = sources(element.name, until=last_day)
        if not posted:
            continue
        months = int(element.months)
        base = book_amount(element, posted)
        # the first month of the writeoff: the month of the start, or of the document that put the element on 39 if it is later
        first_month = max(get_first_day(getdate(element.start_date)), get_first_day(posted[0]["date"]))
        k = month_index(element.start_date, first_day)
        if first_day < first_month or k < 1:
            continue
        if first_day == first_month:
            amount = cumulative(base, months, k)
        elif k <= months:
            amount = cumulative(base, months, k) - cumulative(base, months, k - 1)
        else:
            continue
        if amount <= 0:
            continue
        dr, dr_subconto = _expense(doc, element)
        entries.append(
            {
                "account_dr": dr,
                "subconto_dr": dr_subconto,
                "account_cr": ACCOUNT,
                "subconto_cr": c.lenient(ACCOUNT, income_expense_item=element.income_expense_item),
                "amount": amount,
                "content": f"Списано витрати майбутніх періодів: {element.title}",
                "rule_code": RULE_CODE,
            }
        )
    return entries
