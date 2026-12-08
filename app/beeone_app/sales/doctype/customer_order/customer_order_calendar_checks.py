# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Customer Order: checks of the payment calendar and of the applied discounts (PRD-025).

Source of truth: docs/продажі/замовлення-покупця.md (ТЧ «Платіжний календар», ТЧ «Застосовані знижки»).
The calendar is checked when `use_payment_calendar` is on; the applied discounts are filled by the server only.
"""

from decimal import Decimal

import frappe
from frappe.utils import getdate

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_order.customer_order_calendar_form import HUNDRED, _setting, _vat_of_percent
from beeone_app.sales.doctype.customer_order.customer_order_registry import post_check, save_check

TOLERANCE = Decimal("0.01")
CALENDAR = "payment_calendar"
DETAIL = "auto_discount_detail"


def _calendar_rows(doc):
    if not pricing._get(doc, "use_payment_calendar"):
        return []
    return list(pricing._get(doc, CALENDAR, []) or [])


def _check_calendar_rows(doc, rows):
    document_date = getdate(doc.posting_date) if pricing._get(doc, "posting_date") else None
    for row in rows:
        if document_date and row.payment_date and getdate(row.payment_date) < document_date:
            frappe.throw("Дата оплати не може бути раніше дати замовлення")
        percent = pricing._dec(row.payment_percent)
        if not 0 < percent <= HUNDRED:
            frappe.throw("Відсоток оплати має бути в межах від 0 до 100")
        if pricing._dec(row.payment_amount) <= 0:
            frappe.throw("Сума оплати має бути більшою за нуль")
        row.payment_vat_amount = float(_vat_of_percent(doc, percent))


@save_check
def check_payment_calendar(doc):
    _check_calendar_rows(doc, _calendar_rows(doc))


@post_check
def check_payment_calendar_totals(doc):
    rows = _calendar_rows(doc)
    if not rows:
        return
    if sum((pricing._dec(row.payment_percent) for row in rows), Decimal(0)) != HUNDRED:
        frappe.throw("Сума відсотків оплати має дорівнювати 100 %")
    paid = sum((pricing._dec(row.payment_amount) for row in rows), Decimal(0))
    if paid != pricing._dec(doc.document_amount):
        frappe.throw("Сума оплат не дорівнює сумі документа")


def _combined_percent(method, percents):
    if method == "sum":
        return min(sum(percents, Decimal(0)), HUNDRED)
    if method == "sequential":
        rest = Decimal(1)
        for percent in percents:
            rest *= 1 - percent / HUNDRED
        return (1 - rest) * HUNDRED
    return percents[0] if len(percents) == 1 else None


@save_check
def check_applied_discounts(doc):
    details = list(pricing._get(doc, DETAIL, []) or [])
    if not details:
        return
    # `service_row`: the number is a row of «Послуги», else of «Товари» (T-2755)
    tables = {table: list(pricing._get(doc, table, []) or []) for table in pricing.SALE_TABLES}
    method = _setting("discount_apply_method") or "max"
    winners: dict[tuple, list[Decimal]] = {}
    for row in details:
        table = pricing.SERVICES if row.get("service_row") else pricing.TABLE
        number = int(row.inventory_row or 0)
        if number < 1 or number > len(tables[table]):
            frappe.throw(f"Розшифровка знижок посилається на неіснуючий рядок {number}")
        percent = pricing._dec(row.percent)
        if not 0 < percent <= HUNDRED:
            frappe.throw("Відсоток знижки в розшифровці має бути в межах від 0 до 100")
        if row.is_winner:
            winners.setdefault((table, number), []).append(percent)
    for (table, number), percents in winners.items():
        expected = pricing._dec(tables[table][number - 1].discount_percent)
        combined = _combined_percent(method, percents)
        if combined is None or abs(combined - expected) > TOLERANCE:
            frappe.throw(f"Розшифровка знижок рядка {number} не відповідає відсотку знижки рядка")
