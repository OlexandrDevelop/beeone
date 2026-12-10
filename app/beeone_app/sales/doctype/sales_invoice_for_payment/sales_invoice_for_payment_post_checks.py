# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Sales Invoice for Payment: checks on posting — rows, currency of the contract, debt limit, closed period (PRD-044).

Source of truth: docs/продажі/рахунок-на-оплату.md (section «Перевірки при записі і проведенні», rows «проведення»).
The errors are collected in the order of the spec and thrown as one list; a zero price is a warning only.
The invoice does not change the debt: nothing is written to the register «Розрахунки з покупцями».
"""

from decimal import Decimal

import frappe
from frappe.beeone.registers import posting
from frappe.utils import getdate

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_registry import post_check

PERIOD_MESSAGE = "Дата документа в закритому періоді"


def _fmt(value) -> str:
    """12 345,50 style is not used by the docs examples: «800,00»."""
    return format(Decimal(str(value or 0)).quantize(Decimal("0.01")), "f").replace(".", ",")


def _lock_date(doc):
    """The latest lock date of the Period Lock records that close the day of the document."""
    records = []
    if doc.get("organization"):
        records = frappe.get_all("Period Lock", filters={"organization": doc.organization}, pluck="lock_date")
    if not records:
        records = frappe.get_all("Period Lock", filters=[["organization", "is", "not set"]], pluck="lock_date")
    day = getdate(doc.get("posting_date") or frappe.utils.today())
    dates = [getdate(value) for value in records if getdate(value) >= day]
    return max(dates) if dates else None


def _check_period(doc, errors, with_date=True):
    if not posting.period_locked(doc):
        return
    until = _lock_date(doc) if with_date else None
    errors.append(
        f"{PERIOD_MESSAGE} (до {until.strftime('%d.%m.%Y')})" if until else PERIOD_MESSAGE
    )


LIST_NAMES = {pricing.TABLE: "Товари", pricing.SERVICES: "Послуги"}


def _check_rows(doc, errors):
    """«Товари» and «Послуги» (T-2760): at least one row in either; the columns of every row, by its own list."""
    if not pricing.sale_rows(doc):
        errors.append("Не заповнено списки „Товари“ і „Послуги“")
        return
    for table, list_name in LIST_NAMES.items():
        for no, row in enumerate(doc.get(table) or [], start=1):
            if not row.get("item"):
                errors.append(f"Не заповнено колонку „Номенклатура“ у рядку {no} списку „{list_name}“")
                continue
            if pricing._dec(row.get("qty")) <= 0:
                errors.append(f"Не заповнено колонку „Кількість“ у рядку {no} списку „{list_name}“")
            if not row.get("vat_rate"):
                errors.append(f"Не заповнено колонку „Ставка ПДВ“ у рядку {no} списку „{list_name}“")
            if not row.get("item_variant") and frappe.db.get_value("Item", row.item, "use_variants"):
                errors.append(f"Не заповнено колонку „Характеристика“ у рядку {no} списку „{list_name}“")


def _warn_prices(doc):
    for table, list_name in LIST_NAMES.items():
        for no, row in enumerate(doc.get(table) or [], start=1):
            if row.get("item") and not pricing._dec(row.get("price")):
                frappe.msgprint(f"У рядку {no} списку „{list_name}“ не вказано ціну", indicator="orange")


def _contract(doc):
    if not doc.get("contract"):
        return None
    return frappe.db.get_value(
        "Counterparty Contract",
        doc.contract,
        ["contract_name", "settlement_currency", "credit_limit"],
        as_dict=True,
    )


def _check_currency(doc, contract, errors):
    if contract and contract.settlement_currency and contract.settlement_currency != doc.get("currency"):
        errors.append("Валюта документа не збігається з валютою договору")


def _check_credit_limit(doc, contract, errors):
    """T-2779: the credit line of the contract (docs/взаєморозрахунки/графік-платежів-і-кредитні-лінії.md, А4)."""
    if not contract:
        return
    from beeone_app.settlements import credit_control

    credit_control.check(doc, credit_control.CUSTOMER, errors)


def collect_errors(doc) -> list[str]:
    errors: list[str] = []
    contract = _contract(doc)
    _check_rows(doc, errors)
    _warn_prices(doc)
    _check_currency(doc, contract, errors)
    _check_credit_limit(doc, contract, errors)
    _check_period(doc, errors)
    return errors


@post_check
def check_post(doc):
    errors = collect_errors(doc)
    if errors:
        frappe.throw(errors, as_list=True)


def check_unpost(doc):
    """Unposting in a closed period is refused with the short text."""
    errors: list[str] = []
    _check_period(doc, errors, with_date=False)
    if errors:
        frappe.throw(errors, as_list=True)
