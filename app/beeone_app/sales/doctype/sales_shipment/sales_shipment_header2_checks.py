# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Sales Shipment: save checks of the header — required fields, type of warehouse and department, rate, bank account,
discount card (PRD-061). The totals are counted by the `@totals` handler before the checks run."""

import frappe
from frappe import _

from beeone_app.sales.doctype.sales_shipment.sales_shipment_registry import save_check

REQUIRED = (
    ("warehouse", "Склад"),
    ("department", "Підрозділ"),
    ("currency", "Валюта"),
    ("business_line", "Напрям діяльності"),
)
WAREHOUSE_TYPES = ("warehouse", "retail_store")


def _check_unit(doc, fieldname, allowed, message):
    unit = doc.get(fieldname)
    if not unit:
        return
    unit_type, title = frappe.db.get_value("Business Unit", unit, ["unit_type", "title"])
    if unit_type not in allowed:
        frappe.throw(_(message).format(title or unit), frappe.ValidationError)


@save_check
def check_header_prices(doc):
    for fieldname, label in REQUIRED:
        if not doc.get(fieldname):
            frappe.throw(_("Не заповнено поле „{0}“").format(_(label)), frappe.MandatoryError)
    _check_unit(doc, "warehouse", WAREHOUSE_TYPES, "Структурна одиниця „{0}“ не є складом")
    if doc.get("operation_kind") == "processing_transfer":
        if not doc.get("processor_warehouse"):
            frappe.throw(_("Не заповнено поле „{0}“").format(_("Склад переробника")), frappe.MandatoryError)
        _check_unit(doc, "processor_warehouse", WAREHOUSE_TYPES, "Структурна одиниця „{0}“ не є складом")
    _check_unit(doc, "department", ("department",), "Структурна одиниця „{0}“ не є підрозділом")
    if not (doc.get("exchange_rate") or 0) > 0 or not (doc.get("exchange_multiplicity") or 0) > 0:
        frappe.throw(_("Курс має бути більшим за нуль"), frappe.ValidationError)
    bank_account = doc.get("bank_account")
    if bank_account and doc.get("organization"):
        owner = frappe.db.get_value("Bank Account", bank_account, ["owner_doctype", "owner"])
        if tuple(owner or ()) != ("Organization", doc.organization):
            frappe.throw(_("Банківський рахунок не належить організації"), frappe.ValidationError)
    card = doc.get("discount_card")
    if card:
        owner = frappe.db.get_value("Discount Card", card, "owner_counterparty")
        if owner and owner != doc.get("counterparty"):
            frappe.throw(_("Дисконтна картка не належить контрагенту"), frappe.ValidationError)
