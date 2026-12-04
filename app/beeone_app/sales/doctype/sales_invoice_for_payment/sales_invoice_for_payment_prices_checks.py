# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Invoice for Payment: save checks of the header — rate, discount card, bank account, dates, totals (PRD-041).

Source of truth: docs/продажі/рахунок-на-оплату.md (sections «Перевірки при записі і проведенні», «Поведінка полів ›
Шапка»). The ownership of the contract is checked by PRD-040; the currency of the contract on post by PRD-044.
"""

import frappe
from frappe import _
from frappe.utils import getdate

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_registry import save_check


def _require(doc, fieldname, label):
    value = pricing._get(doc, fieldname)
    if value in (None, "", 0):
        frappe.throw(_("Не заповнено поле „{0}“").format(_(label)), frappe.MandatoryError)


@save_check
def check_mandatory_header(doc):
    for fieldname, label in (
        ("contract", "Договір"),
        ("currency", "Валюта"),
        ("bank_account", "Банківський рахунок"),
        ("due_date", "Оплатити до"),
    ):
        _require(doc, fieldname, label)


@save_check
def check_rate_positive(doc):
    if not pricing._dec(pricing._get(doc, "exchange_rate")) > 0:
        frappe.throw(_("Не заповнено поле „{0}“").format(_("Курс")), frappe.MandatoryError)
    if not pricing._dec(pricing._get(doc, "exchange_multiplicity")) > 0:
        frappe.throw(_("Не заповнено поле „{0}“").format(_("Кратність")), frappe.MandatoryError)


@save_check
def check_discount_card_owner(doc):
    card = pricing._get(doc, "discount_card")
    if not card:
        return
    title, owner = frappe.db.get_value("Discount Card", card, ["title", "owner_counterparty"])
    if owner and owner != pricing._get(doc, "counterparty"):
        frappe.throw(_("Картка „{0}“ належить іншому контрагенту").format(title or card), frappe.ValidationError)


@save_check
def check_bank_account_owner(doc):
    account = pricing._get(doc, "bank_account")
    if not account:
        return
    owner_doctype, owner = frappe.db.get_value("Bank Account", account, ["owner_doctype", "owner"])
    if owner_doctype != "Organization" or owner != pricing._get(doc, "organization"):
        frappe.throw(_("Банківський рахунок не належить організації"), frappe.ValidationError)


@save_check
def check_dates(doc):
    posting = pricing._get(doc, "posting_date")
    if not posting:
        return
    due = pricing._get(doc, "due_date")
    if due and getdate(due) < getdate(posting):
        frappe.throw(_("Дата оплати не може бути раніше дати рахунку"), frappe.ValidationError)
    valid_until = pricing._get(doc, "valid_until")
    if valid_until and getdate(valid_until) < getdate(posting):
        frappe.throw(_("Дійсний до не може бути раніше дати рахунку"), frappe.ValidationError)


@save_check
def check_totals(doc):
    """The totals follow the rows on every save, a value written by hand is replaced."""
    pricing.recalc_totals(doc)
