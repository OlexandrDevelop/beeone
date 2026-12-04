# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Order: checks of the service fields of the header (PRD-022).

Source of truth: docs/продажі/замовлення-покупця.md (Поведінка полів › Шапка). The totals are recalculated from the rows
by `recalculate_totals` before these checks run, so a value sent by the client is never kept. The lock of the «Скасоване»
group is checked by `customer_order_status.check_state`.
"""

import frappe
from frappe.utils import getdate

from beeone_app.sales.doctype.customer_order.customer_order_registry import post_check, save_check
from beeone_app.sales.doctype.customer_order.customer_order_service_form import has_reserve

REQUIRED = (("department", "Підрозділ"), ("order_state", "Стан замовлення"))


@save_check
def check_service_header(doc):
    for fieldname, label in REQUIRED:
        if not doc.get(fieldname):
            frappe.throw(f"Не заповнено поле „{label}“", frappe.MandatoryError)
    if doc.get("shipment_date") and doc.get("posting_date") and getdate(doc.shipment_date) < getdate(doc.posting_date):
        frappe.throw("Дата відвантаження не може бути раніше дати замовлення")
    account = doc.get("bank_account")
    if account and doc.get("organization"):
        owner = frappe.db.get_value("Bank Account", account, ["owner_doctype", "owner"])
        if tuple(owner or ()) != ("Organization", doc.organization):
            frappe.throw(f"Банківський рахунок „{account}“ не належить організації „{doc.organization}“")


@post_check
def check_reserve_warehouse(doc):
    if has_reserve(doc) and not doc.get("reserve_warehouse"):
        frappe.throw("Не заповнено поле „Склад резерву“", frappe.MandatoryError)
