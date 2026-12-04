# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Warnings of the Counterparty Contract: they are shown, but never block the save (KNT-023).

Source of truth: docs/контрагенти/договори-контрагентів.md, "Поведінка полів › Номер договору,
Дата договору, Дійсний до, Вид договору" and "Перевірки при записі".
"""

import frappe
from frappe import _
from frappe.utils import getdate

from beeone_app.counterparties import usage

CONTRACT = "Counterparty Contract"
DATE_FIELDS = ("posting_date", "transaction_date")
KIND_FLAGS = {
    "with_customer": ("is_customer", "покупець"),
    "with_supplier": ("is_supplier", "постачальник"),
}


def _format_date(date) -> str:
    return getdate(date).strftime("%d.%m.%Y")


def _duplicate_warning(doc):
    number = (doc.contract_number or "").strip()
    if not number or not doc.counterparty or not doc.contract_date:
        return None
    filters = {
        "counterparty": doc.counterparty,
        "contract_number": doc.contract_number,
        "contract_date": getdate(doc.contract_date),
    }
    if not doc.is_new():
        filters["name"] = ("!=", doc.name)
    if not frappe.db.exists(CONTRACT, filters):
        return None
    return _("Договір № {0} від {1} цього контрагента вже існує").format(number, _format_date(doc.contract_date))


def _first_document(contract):
    """(date, name) of the earliest document that refers to the contract; None when none has a date."""
    first = None
    for doctype, name in usage.contract_usage(contract):
        if not frappe.db.table_exists(doctype):
            continue
        for field in DATE_FIELDS:
            if not frappe.db.has_column(doctype, field):
                continue
            value = frappe.db.get_value(doctype, name, field)
            if value:
                value = getdate(value)
                if first is None or value < first[0]:
                    first = (value, name)
            break
    return first


def _date_warning(doc):
    if doc.is_new() or not doc.contract_date:
        return None
    first = _first_document(doc.name)
    if first and getdate(doc.contract_date) > first[0]:
        return _("Дата договору пізніша за дату документа „{0}“").format(first[1])
    return None


def _kind_warning(doc):
    flag = KIND_FLAGS.get(doc.contract_kind)
    if not flag or not doc.counterparty:
        return None
    field, label = flag
    if frappe.db.get_value("Counterparty", doc.counterparty, field):
        return None
    return _("Контрагент „{0}“ не позначений як {1}").format(doc.counterparty, _(label))


def contract_warnings(doc) -> list[str]:
    """Warnings for the contract being saved, in the order of the spec."""
    checks = (_duplicate_warning, _date_warning, _kind_warning)
    return [text for text in (check(doc) for check in checks) if text]


def expired_warning(contract, on_date):
    """«Строк дії договору „{д}“ закінчився {дата}» when valid_until < on_date, otherwise None.

    Called by the sales and purchase documents; the choice of the contract is not blocked.
    """
    if isinstance(contract, str):
        contract = frappe.get_doc(CONTRACT, contract)
    if not contract.valid_until or not on_date:
        return None
    if getdate(contract.valid_until) >= getdate(on_date):
        return None
    name = contract.contract_name or contract.name
    return _("Строк дії договору „{0}“ закінчився {1}").format(name, _format_date(contract.valid_until))
