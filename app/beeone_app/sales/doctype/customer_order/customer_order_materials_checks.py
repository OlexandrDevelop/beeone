# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Order, kind «Замовлення-наряд»: checks of the «Матеріали» rows (PRD-029).

Source of truth: docs/продажі/замовлення-покупця.md («Поведінка колонок ТЧ „Матеріали“»). The free balance of the reserve
of the own materials is checked together with the «Запаси»/works rows by `customer_order_post_checks._check_reserve`, which
covers the table «Матеріали» too (the same text, one need per item, variant and batch).
"""

import frappe

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_order.customer_order_item_row_checks import _check_batch, _check_uom, _check_variant
from beeone_app.sales.doctype.customer_order.customer_order_materials_form import (
    CUSTOMER_LOCKED_COLUMNS,
    TABLE,
    is_customer_material,
)
from beeone_app.sales.doctype.customer_order.customer_order_post_checks import _canceled
from beeone_app.sales.doctype.customer_order.customer_order_registry import save_check
from beeone_app.sales.doctype.customer_order.customer_order_works_form import recalc_work_order_totals

TABLE_LABEL = "Матеріали"
TOLERANCE = pricing.Decimal("0.01")


def _is_work_order(doc) -> bool:
    return doc.get("operation_kind") == "work_order"


def _rows(doc):
    return list(doc.get(TABLE) or [])


def _check_material_item(row, no):
    item = frappe.db.get_value("Item", row.item, ["name", "item_name", "is_group", "item_type", "disabled"], as_dict=True)
    if not item:
        return None
    if item.is_group:
        frappe.throw(f"Не можна вибрати групу „{item.name}“ (рядок {no})")
    if item.disabled:
        frappe.throw(f"Номенклатуру „{item.item_name}“ (рядок {no}) позначено на видалення")
    if item.item_type != "stock":
        frappe.throw(f"Номенклатура „{item.item_name}“ (рядок {no}) не є запасом")
    return item


def _check_row_choice(row, no):
    if not row.item:
        return
    item = _check_material_item(row, no)
    if not item:
        return
    if row.item_variant:
        _check_variant(row, item, no)
    if row.batch:
        _check_batch(row, item, no)
    uom = _check_uom(row, item, no) if row.uom else None
    if uom and frappe.db.get_value("UOM", uom, "is_integer") and pricing._dec(row.qty) != pricing._dec(row.qty).to_integral_value() and not frappe.flags.get("in_migration_utp"):
        frappe.throw(f"Кількість у рядку {no} має бути цілою")


def _check_customer_row(row, no):
    if any(pricing._dec(row.get(column)) for column in CUSTOMER_LOCKED_COLUMNS):
        frappe.throw(f"У рядку {no} матеріали замовника не мають суми і резерву")


def _check_own_row(doc, row, no):
    if pricing._dec(row.price) < 0:
        frappe.throw(f"Ціна в рядку {no} не може бути від'ємною")
    reserve = pricing._dec(row.reserve)
    if reserve < 0 or reserve > pricing._dec(row.qty):
        frappe.throw(f"Резерв у рядку {no} перевищує кількість")
    calculated = pricing._amount_without_discount(row)
    if abs(pricing._dec(row.amount) - calculated) > TOLERANCE:
        frappe.throw(f"Сума в рядку {no} не відповідає кількості й ціні")
    row.amount = float(calculated)
    pricing._count_vat(doc, row)


@save_check
def check_materials_rows(doc):
    """Choice of the rows, the materials of the customer without sums and reserve, A2 of the own rows; the totals follow."""
    if not _is_work_order(doc):
        return
    for no, row in enumerate(_rows(doc), start=1):
        # the choice is checked first: a customer row of a foreign item is rejected by the choice
        _check_row_choice(row, no)
        if is_customer_material(row):
            _check_customer_row(row, no)
        else:
            _check_own_row(doc, row, no)
    recalc_work_order_totals(doc)


@save_check
def check_materials_posting_columns(doc):
    """On posting (the document is being submitted): `item` and `qty` > 0 with the text of the docs for the table «Матеріали»."""
    if not _is_work_order(doc) or doc.docstatus != 1 or _canceled(doc):
        return
    for no, row in enumerate(_rows(doc), start=1):
        if not row.get("item"):
            frappe.throw(f"Не заповнено колонку „Номенклатура“ у рядку {no} списку „{TABLE_LABEL}“")
        if pricing._dec(row.qty) <= 0:
            frappe.throw(f"Не заповнено колонку „Кількість“ у рядку {no} списку „{TABLE_LABEL}“")
        use_variants, use_batches = frappe.db.get_value("Item", row.item, ["use_variants", "use_batches"]) or (0, 0)
        if use_variants and not row.get("item_variant"):
            frappe.throw(f"Не заповнено колонку „Характеристика“ у рядку {no} списку „{TABLE_LABEL}“")
        if use_batches and not row.get("batch"):
            frappe.throw(f"Не заповнено колонку „Партія“ у рядку {no} списку „{TABLE_LABEL}“")
