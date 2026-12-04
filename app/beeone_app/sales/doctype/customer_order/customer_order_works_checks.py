# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Order, kind «Замовлення-наряд»: checks of the work interval, the default performer and the «Роботи і послуги» rows (PRD-028).

Source of truth: docs/продажі/замовлення-покупця.md («Додаткові перевірки замовлення-наряду», «Поведінка додаткових полів
шапки», «Поведінка колонок ТЧ „Роботи і послуги“»). The lock of `work_start`/`work_end` in the groups «Завершене» and
«Скасоване» is the lock of the whole header in `customer_order_status.check_state` (PRD-033).
"""

import frappe
from frappe.utils import get_datetime

from beeone_app.company.settings import is_enabled
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_order import customer_order_lines_checks as line_checks
from beeone_app.sales.doctype.customer_order.customer_order_item_row_checks import _check_uom, _check_variant
from beeone_app.sales.doctype.customer_order.customer_order_post_checks import _canceled
from beeone_app.sales.doctype.customer_order.customer_order_registry import save_check
from beeone_app.sales.doctype.customer_order.customer_order_works_form import (
    TABLE,
    WORK_ITEM_TYPES,
    recalc_work_order_totals,
)

TABLE_LABEL = "Роботи і послуги"


def _is_work_order(doc) -> bool:
    return doc.get("operation_kind") == "work_order"


def _rows(doc):
    return list(doc.get(TABLE) or [])


# ---------------------------------------------------------------- header


def _check_interval(doc):
    for fieldname, label in (("work_start", "Початок робіт"), ("work_end", "Закінчення робіт")):
        if not doc.get(fieldname):
            frappe.throw(f"Не заповнено поле „{label}“", frappe.MandatoryError)
    if get_datetime(doc.work_end) < get_datetime(doc.work_start):
        frappe.throw("Закінчення робіт раніше за початок")


def _check_default_performer(doc):
    performer = doc.get("default_performer")
    if not performer:
        return
    organization, state, title = frappe.db.get_value("Employee", performer, ["organization", "state", "title"]) or (None,) * 3
    if organization != doc.get("organization") or state == "dismissed":
        frappe.throw(f"Співробітник „{title or performer}“ не працює в організації")


@save_check
def check_work_order_header(doc):
    if not _is_work_order(doc):
        return
    if not is_enabled("use_work_orders"):
        frappe.throw("Замовлення-наряди вимкнено в налаштуваннях обліку")
    _check_interval(doc)
    _check_default_performer(doc)


# ---------------------------------------------------------------- «Роботи і послуги»


def _check_work_item(row, no):
    item = frappe.db.get_value("Item", row.item, ["name", "item_name", "is_group", "item_type", "disabled"], as_dict=True)
    if not item:
        return None
    if item.is_group:
        frappe.throw(f"Не можна вибрати групу „{item.name}“ (рядок {no})")
    if item.disabled:
        frappe.throw(f"Номенклатуру „{item.item_name}“ (рядок {no}) позначено на видалення")
    if item.item_type not in WORK_ITEM_TYPES:
        frappe.throw(f"Номенклатура „{item.item_name}“ (рядок {no}) не є роботою або послугою")
    return item


def _check_row(row, no):
    if pricing._dec(row.duration_hours) < 0:
        frappe.throw(f"Тривалість у рядку {no} не може бути від'ємною")
    if not row.item:
        return
    item = _check_work_item(row, no)
    if not item:
        return
    if row.item_variant:
        _check_variant(row, item, no)
    uom = _check_uom(row, item, no) if row.uom else None
    if uom and frappe.db.get_value("UOM", uom, "is_integer") and pricing._dec(row.qty) != pricing._dec(row.qty).to_integral_value() and not frappe.flags.get("in_migration_utp"):
        frappe.throw(f"Кількість у рядку {no} має бути цілою")


@save_check
def check_works_rows(doc):
    """Choice of the rows, then the arithmetic of A2 as for «Запаси» (the same functions of PRD-026); the totals follow the rows."""
    if not _is_work_order(doc):
        return
    rows = _rows(doc)
    for no, row in enumerate(rows, start=1):
        _check_row(row, no)
    line_checks._check_price(rows)
    line_checks._check_percent(rows)
    line_checks._check_discount_amount(rows)
    line_checks._check_amount(rows)
    line_checks._check_vat_amount(doc, rows)
    line_checks._check_vat_rate(doc, rows)
    for row in rows:
        amount = pricing._dec(row.amount)
        row.total = float(amount if doc.amount_includes_vat else amount + pricing._dec(row.vat_amount))
    recalc_work_order_totals(doc)


@save_check
def check_works_posting_columns(doc):
    """On posting (the document is being submitted): `qty` > 0 with the text of the docs for the table «Роботи і послуги».

    The common post check of PRD-027 names the table «Запаси» for every row, so the works are checked here first,
    while the document is validated for the submit. The zero price warning of that check covers the works too.
    """
    if not _is_work_order(doc) or doc.docstatus != 1 or _canceled(doc):
        return
    for no, row in enumerate(_rows(doc), start=1):
        if not row.get("item"):
            frappe.throw(f"Не заповнено колонку „Номенклатура“ у рядку {no} списку „{TABLE_LABEL}“")
        if pricing._dec(row.qty) <= 0:
            frappe.throw(f"Не заповнено колонку „Кількість“ у рядку {no} списку „{TABLE_LABEL}“")
