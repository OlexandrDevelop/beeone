# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Cash limits shared by the cash documents (GRO-126; reused by «Надходження в касу»).

The daily limit of cash settlements with a counterparty blocks the posting; the balance limit of a cash box
only warns.
"""

import frappe
from frappe.utils import add_days, flt, getdate

BUSINESS_KINDS = ("legal_entity", "sole_proprietor")


def counterparty_type(counterparty) -> str:
    """`business` for a legal entity or a sole proprietor, `individual` for a private person."""
    kind = frappe.db.get_value("Counterparty", counterparty, "counterparty_kind")
    return "individual" if kind == "individual" else "business"


def daily_cash_total(organization, counterparty, date, exclude_registrar=None) -> float:
    """Posted cash receipts and payments with the counterparty on the calendar day, in the accounting currency."""
    day = getdate(date)
    values = {"organization": organization, "counterparty": counterparty, "day": day, "name": exclude_registrar or ""}
    total = frappe.db.sql(
        """select coalesce(sum(abs(amount)), 0) from `tabCash Balance`
        where organization = %(organization)s and cash_kind = 'cash' and counterparty = %(counterparty)s
        and posting_date = %(day)s and coalesce(registrar, '') != %(name)s""",
        values,
    )[0][0]
    return flt(total, 2)


def limit_for(kind, date) -> float:
    """The daily limit for the counterparty type on the date: the latest `cash_limits` record, else the constant."""
    from beeone_app.money.doctype.cash_limit.cash_limit import get_cash_limit

    return get_cash_limit(kind, date)


def check_counterparty_daily_limit(organization, counterparty, date, amount, exclude_registrar=None) -> None:
    """Throw when the day total with the counterparty, including `amount` of the document, exceeds the limit."""
    if not counterparty:
        return
    limit = limit_for(counterparty_type(counterparty), date)
    total = daily_cash_total(organization, counterparty, date, exclude_registrar) + flt(amount, 2)
    if round(total, 2) > limit:
        frappe.throw(f"Перевищено добовий ліміт готівкових розрахунків з контрагентом ({limit:.2f} грн)")


def payroll_days(organization, date) -> bool:
    """True when a posted payroll payment of the organization falls on `date` or in the 5 working days (Mon–Fri) before it."""
    day = getdate(date)
    start, left = day, 5
    while left:
        start = add_days(start, -1)
        if start.weekday() < 5:
            left -= 1
    return bool(
        frappe.db.exists(
            "Cash Payment",
            {
                "organization": organization,
                "operation_kind": "payroll",
                "docstatus": 1,
                "posting_date": ("between", [start, day]),
            },
        )
    )


def cash_box_limit_warning(cash_box, date, organization=None) -> str | None:
    """Warning text when the balance at the end of `date` exceeds the cash limit of the box (0 — not checked).

    Not shown on the payroll days when the organization is given (GRO-108).
    """
    if not cash_box or not date:
        return None
    if organization and payroll_days(organization, date):
        return None
    box = frappe.db.get_value("Cash Box", cash_box, ["title", "cash_limit"], as_dict=True)
    limit = flt(box.cash_limit, 2) if box else 0
    if limit <= 0:
        return None
    balance = flt(
        frappe.db.sql(
            """select coalesce(sum(amount_currency), 0) from `tabCash Balance`
            where cash_kind = 'cash' and cash_account = %s and posting_date < %s""",
            (cash_box, add_days(getdate(date), 1)),
        )[0][0],
        2,
    )
    if balance <= limit:
        return None
    return f"Залишок каси „{box.title or cash_box}“ {balance:.2f} перевищує ліміт {limit:.2f}; перевищення потрібно здати в банк"
