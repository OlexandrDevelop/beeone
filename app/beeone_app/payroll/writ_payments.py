"""Payment Order reservations and conversion to bank payment (T-2584)."""

import frappe
from frappe import _
from frappe.utils import get_first_day, getdate

from beeone_app.payroll.writs import WRIT, d, money, posted_rows


def paid(order):
    return bool(
        frappe.db.exists("Bank Payment", {"payment_order": order, "docstatus": 1})
    )


def orders(writ, exclude=None):
    return frappe.get_all(
        "Payment Order",
        filters={
            "organization": writ.organization,
            "counterparty": writ.payee,
            "writ_of_execution": ["!=", ""],
            "deletion_mark": 0,
            "order_state": ["!=", "rejected"],
            "name": ["!=", exclude or ""],
        },
        fields=[
            "name",
            "writ_of_execution",
            "writ_pay_period",
            "document_amount",
            "bank_payment",
        ],
        limit_page_length=0,
    )


def balance(writ, period, exclude=None):
    period = get_first_day(period)
    held = sum(
        (
            d(r.amount)
            for r in posted_rows(writ.organization, writ.employee)
            if r.writ_of_execution == writ.name and getdate(r.pay_period) == period
        ),
        d(0),
    )
    reserved, pending = d(0), d(0)
    for order in orders(writ, exclude):
        if (
            order.writ_of_execution == writ.name
            and order.writ_pay_period
            and getdate(order.writ_pay_period) == period
        ):
            reserved += d(order.document_amount)
        if not paid(order.name):
            pending += d(order.document_amount)
    ledger = frappe.db.sql(
        """select coalesce(sum(
        case when account_cr='6853' and subconto_cr_1=%(payee)s then amount else 0 end
        - case when account_dr='6853' and subconto_dr_1=%(payee)s then amount else 0 end),0)
        from `tabLedger Entry` where organization=%(org)s""",
        {"org": writ.organization, "payee": writ.payee},
    )[0][0]
    return max(d(0), money(min(held - reserved, d(ledger) - pending)))


@frappe.whitelist()
def make_payment_order(name, pay_period):
    from beeone_app.money.doctype.payment_order.payment_order_basis import _new_order

    writ = frappe.get_doc(WRIT, name)
    writ.check_permission("read")
    frappe.has_permission("Payment Order", "create", throw=True)
    amount = balance(writ, pay_period)
    if amount <= 0:
        frappe.throw(_("Немає залишку утримань до перерахування"))
    doc = _new_order("other", writ.organization, "UAH")
    doc.counterparty, doc.counterparty_bank_account = (
        writ.payee,
        writ.payee_bank_account,
    )
    doc.writ_of_execution, doc.writ_pay_period = writ.name, get_first_day(pay_period)
    doc.document_amount = amount
    doc.payment_priority = "1" if writ.writ_kind != "other" else "4"
    doc.payment_purpose = _("Утримання за виконавчим документом {0} за {1}").format(
        writ.document_number, str(doc.writ_pay_period)[:7]
    )
    return doc


def validate_order(doc):
    before = doc.get_doc_before_save()
    if (
        before
        and before.get("writ_of_execution")
        and any(
            str(doc.get(f) or "") != str(before.get(f) or "")
            for f in (
                "writ_of_execution",
                "writ_pay_period",
                "organization",
                "counterparty",
            )
        )
    ):
        frappe.throw(_("Реквізити використаного виконавчого документа незмінні"))
    if not doc.get("writ_of_execution"):
        return
    writ = frappe.get_doc(WRIT, doc.writ_of_execution)
    writ.check_permission("read")
    # Serialize reservations sharing the same organization and creditor.
    frappe.db.sql(
        'select name from "tabCounterparty" where name=%s for update', (writ.payee,)
    )
    if (
        doc.organization != writ.organization
        or doc.counterparty != writ.payee
        or doc.counterparty_bank_account != writ.payee_bank_account
        or doc.operation_kind != "other"
        or doc.currency != "UAH"
        or not doc.writ_pay_period
    ):
        frappe.throw(_("Невірні реквізити платежу за виконавчим документом"))
    if doc.order_state == "rejected" or doc.deletion_mark:
        if paid(doc.name):
            frappe.throw(_("Спочатку скасуйте банківський платіж"))
        return
    # A paid order no longer reserves the accounting balance; its requisites are immutable.
    if paid(doc.name):
        before = doc.get_doc_before_save()
        if before and any(
            str(doc.get(f) or "") != str(before.get(f) or "")
            for f in ("document_amount", "writ_of_execution", "writ_pay_period")
        ):
            frappe.throw(_("Спочатку скасуйте банківський платіж"))
        return
    if money(doc.document_amount) <= 0 or money(doc.document_amount) > balance(
        writ, doc.writ_pay_period, doc.name
    ):
        frappe.throw(_("Сума перевищує залишок утримань до перерахування"))


def check_accrual_change(doc, cancel=False):
    old = frappe.get_all(
        "Payroll Accrual Deduction",
        filters={"parent": doc.name},
        fields=["writ_of_execution"],
    )
    names = {r.writ_of_execution for r in old if r.writ_of_execution}
    names.update(
        r.get("writ_of_execution") for r in doc.deductions if r.get("writ_of_execution")
    )
    for name in sorted(names):
        writ = frappe.get_doc(WRIT, name)
        frappe.db.sql(
            'select name from "tabCounterparty" where name=%s for update', (writ.payee,)
        )
        old_period = frappe.db.get_value("Payroll Accrual", doc.name, "pay_period")
        active_orders = [o for o in orders(writ) if o.writ_of_execution == name]
        if (
            active_orders
            and old_period
            and getdate(old_period) != getdate(doc.pay_period)
        ):
            frappe.throw(
                _("Спочатку скасуйте платіж і відхиліть платіжне доручення стягувачу")
            )
        held = sum(
            (
                d(r.amount)
                for r in posted_rows(writ.organization, writ.employee, doc.name)
                if r.writ_of_execution == name
                and getdate(r.pay_period) == get_first_day(doc.pay_period)
            ),
            d(0),
        )
        if not cancel:
            held += sum(
                (
                    d(r.amount)
                    for r in doc.deductions
                    if r.get("writ_of_execution") == name
                ),
                d(0),
            )
        reserved = sum(
            (
                d(o.document_amount)
                for o in orders(writ)
                if o.writ_of_execution == name
                and o.writ_pay_period
                and getdate(o.writ_pay_period) == get_first_day(doc.pay_period)
            ),
            d(0),
        )
        if reserved > held:
            frappe.throw(
                _("Спочатку скасуйте платіж і відхиліть платіжне доручення стягувачу")
            )


def validate_bank_payment(doc):
    if not doc.get("payment_order"):
        return
    order = frappe.get_doc("Payment Order", doc.payment_order)
    if not order.get("writ_of_execution"):
        return
    order.check_permission("read")
    if (
        order.order_state == "rejected"
        or order.deletion_mark
        or doc.operation_kind != "other_settlements"
        or doc.ledger_account != "6853"
        or doc.counterparty != order.counterparty
        or doc.organization != order.organization
        or money(doc.document_amount) != money(order.document_amount)
    ):
        frappe.throw(_("Невірні реквізити платежу за виконавчим документом"))
