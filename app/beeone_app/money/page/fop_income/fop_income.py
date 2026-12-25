# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Сторінка «Доходи» режиму ФОП: тонка обгортка над beeone_app.money.fop_income."""

import frappe

from beeone_app.money import fop_import, fop_income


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
def add_income(amount=None, organization=None, payment="cash", date=None, counterparty=None, currency=None, comment=None) -> dict:
    return fop_income.add_income(amount, organization, payment, date, counterparty, comment=comment, currency=currency)


@frappe.whitelist()
def get_operations(organization=None, date_from=None, date_to=None) -> dict:
    return fop_income.operations(organization, date_from, date_to)


@frappe.whitelist()
def cancel_income(document_type=None, document=None) -> dict:
    return fop_income.cancel_income(document_type, document)


@frappe.whitelist()
def convert(amount=None, currency=None, date=None) -> dict:
    """«Як пораховано» валютного доходу (курс НБУ на дату, ПКУ п. 292.15)."""
    return fop_income.conversion(amount, currency, date)


@frappe.whitelist()
def import_template(kind="income") -> str:
    return fop_import.template(kind)


@frappe.whitelist()
def import_preview(kind="income", text=None, file_url=None, organization=None) -> dict:
    if kind == "clients":
        return fop_import.clients_preview(text, file_url)
    return fop_import.income_preview(text, file_url, organization)


@frappe.whitelist()
def import_run(kind="income", text=None, file_url=None, organization=None) -> dict:
    if kind == "clients":
        return fop_import.clients_import(text, file_url)
    return fop_import.income_import(text, file_url, organization)
