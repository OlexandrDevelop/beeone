# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Сторінка «Доходи» режиму ФОП: тонка обгортка над beeone_app.money.fop_income."""

import frappe

from beeone_app.money import fop_income


@frappe.whitelist()
def get_feed(organization=None, date_from=None, date_to=None) -> dict:
    return fop_income.get_feed(organization, date_from, date_to)


@frappe.whitelist()
def answer_line(line=None, answer=None, reason=None) -> dict:
    return fop_income.answer_line(line, answer, reason)


@frappe.whitelist()
def switch(document_type=None, document=None, target=None, reason=None) -> dict:
    return fop_income.switch(document_type, document, target, reason)


@frappe.whitelist()
def add_income(amount=None, organization=None, payment="cash", date=None, counterparty=None) -> dict:
    return fop_income.add_income(amount, organization, payment, date, counterparty)


@frappe.whitelist()
def get_operations(organization=None, date_from=None, date_to=None) -> dict:
    return fop_income.operations(organization, date_from, date_to)


@frappe.whitelist()
def cancel_income(document_type=None, document=None) -> dict:
    return fop_income.cancel_income(document_type, document)
