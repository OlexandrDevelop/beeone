# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Service Act: save checks — rate, multiplicity, business line, period (PRD-091).

Source of truth: docs/продажі/акт-виконаних-робіт.md (section «Поведінка полів › Шапка»).
"""

import frappe
from frappe import _

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.service_act.service_act_registry import save_check


@save_check
def check_rate_and_multiplicity(doc):
    for fieldname, label in (("exchange_rate", "Курс"), ("exchange_multiplicity", "Кратність")):
        if not pricing._dec(doc.get(fieldname)) > 0:
            frappe.throw(_("Не заповнено поле „{0}“").format(_(label)), frappe.MandatoryError)


@save_check
def check_business_line(doc):
    if not doc.get("business_line"):
        frappe.throw(_("Не заповнено поле „{0}“").format(_("Напрям діяльності")), frappe.MandatoryError)


@save_check
def check_period(doc):
    start, end = doc.get("period_from"), doc.get("period_to")
    if start and end and str(end)[:10] < str(start)[:10]:
        frappe.throw(_("Закінчення раніше за початок"), frappe.ValidationError)
