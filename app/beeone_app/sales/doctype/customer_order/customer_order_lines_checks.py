# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Customer Order: server checks of the rows of «Запаси» on save (PRD-026).

Source of truth: docs/продажі/замовлення-покупця.md (section «Поведінка полів › ТЧ «Запаси»»,
«Перевірки при записі і проведенні»). The arithmetic reuses the functions of `pricing.py` (PRD-023).
"""

from decimal import Decimal

import frappe

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_order.customer_order_registry import save_check

TOLERANCE = Decimal("0.01")
PERCENT_LIMIT = Decimal(100)
OPERATION_NAMES = {"sale": "Замовлення на продаж", "work_order": "Замовлення-наряд"}
TABLE_NAMES = {
    "inventory": "Товари",
    "services": "Послуги",
    "works": "Роботи і послуги",
    "materials": "Матеріали",
    "performers": "Виконавці",
}
FORBIDDEN_TABLES = {
    "sale": ("works", "materials", "performers"),
    "work_order": ("inventory", "services"),
}


def _rows(doc, table=pricing.TABLE):
    return list(doc.get(table) or [])


def _check_price(rows):
    for no, row in enumerate(rows, start=1):
        if pricing._dec(row.price) < 0:
            frappe.throw(f"Ціна в рядку {no} не може бути від'ємною")


def _check_percent(rows):
    for no, row in enumerate(rows, start=1):
        if abs(pricing._dec(row.discount_percent)) > PERCENT_LIMIT:
            frappe.throw(f"Відсоток знижки в рядку {no} поза діапазоном від −100 до 100")


def _check_discount_amount(rows):
    for no, row in enumerate(rows, start=1):
        if pricing._dec(row.discount_amount) > pricing._amount_without_discount(row):
            frappe.throw(f"Сума знижки в рядку {no} перевищує суму рядка")


def _check_amount(rows):
    """Reject a difference above 0,01; a smaller one is corrected silently."""
    for no, row in enumerate(rows, start=1):
        calculated = pricing._amount_without_discount(row) - pricing._dec(row.discount_amount)
        if abs(pricing._dec(row.amount) - calculated) > TOLERANCE:
            frappe.throw(f"Сума в рядку {no} не відповідає кількості, ціні й знижці")
        row.amount = float(calculated)


def _calculated_vat(doc, row) -> Decimal:
    amount = pricing._dec(row.amount)
    rate = pricing._vat_rate(row)
    if doc.amount_includes_vat:
        return pricing._round2(amount * rate / (100 + rate))
    return pricing._round2(amount * rate / 100)


def _check_vat_amount(doc, rows):
    """The deviations of the rows together may not exceed 0,01 per row of the table."""
    total = Decimal(0)
    first = None
    for no, row in enumerate(rows, start=1):
        deviation = abs(pricing._dec(row.vat_amount) - _calculated_vat(doc, row))
        if deviation and first is None:
            first = no
        total += deviation
    if total > TOLERANCE * len(rows):
        frappe.throw(f"Сума ПДВ у рядку {first} не відповідає ставці")


def _check_vat_rate(doc, rows):
    for no, row in enumerate(rows, start=1):
        if doc.vat_taxation == "not_taxable":
            if not row.vat_rate or frappe.db.get_value("VAT Rate", row.vat_rate, "vat_kind") != "exempt":
                frappe.throw(f"У рядку {no} для документа без ПДВ допускається лише ставка „Без ПДВ“")
        elif not row.vat_rate:
            frappe.throw(f"У рядку {no} не вказано ставку ПДВ")


def _check_operation_kind(doc):
    kind = doc.operation_kind or "sale"
    for table in FORBIDDEN_TABLES.get(kind, ()):
        if doc.get(table):
            frappe.throw(
                f"Для виду операції „{OPERATION_NAMES[kind]}“ табличну частину „{TABLE_NAMES[table]}“ не заповнюють"
            )


def _recompute_totals(doc, rows):
    """Row `total` and the totals of the header follow the checked rows silently."""
    for row in rows:
        amount = pricing._dec(row.amount)
        row.total = float(amount if doc.amount_includes_vat else amount + pricing._dec(row.vat_amount))
    pricing.recalc_totals(doc)


@save_check
def check_inventory_lines(doc):
    # «Товари» and «Послуги» are checked the same way, each with its own row numbers (T-2755)
    for table in pricing.SALE_TABLES:
        rows = _rows(doc, table)
        _check_price(rows)
        _check_percent(rows)
        _check_discount_amount(rows)
        _check_amount(rows)
        _check_vat_amount(doc, rows)
        _check_vat_rate(doc, rows)
    _check_operation_kind(doc)
    _recompute_totals(doc, [row for table in pricing.SALE_TABLES for row in _rows(doc, table)])
