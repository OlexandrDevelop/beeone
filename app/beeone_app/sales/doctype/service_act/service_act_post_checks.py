# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Service Act: checks on posting and unposting — rows, currency, order balance, period (PRD-093).

Source of truth: docs/продажі/акт-виконаних-робіт.md (section «Перевірки при записі і проведенні»,
«Поведінка полів › Кількість, Замовлення покупця в рядку, Дата, Договір»).
The errors are collected in the order of the spec and thrown as one list; the warnings (a zero price,
a quantity above the balance of the order) go to `msgprint` and do not block.
"""

import frappe
from frappe.beeone.registers import posting
from frappe.utils import flt, getdate

from beeone_app.inventory.balances import _number
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.service_act.service_act_registry import post_check, save_check
from beeone_app.sales.doctype.service_act.service_act_rows_form import SERVICE_TYPES, TABLE

REGISTER = "Customer Orders Register"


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
        f"Дата документа в закритому періоді (до {until.strftime('%d.%m.%Y')})"
        if until
        else "Дата документа в закритому періоді"
    )


def _check_rows(rows, errors):
    for no, row in enumerate(rows, start=1):
        if not row.get("item"):
            errors.append(f"Не заповнено колонку „Номенклатура“ у рядку {no} списку „Послуги“")
            continue
        if pricing._dec(row.get("qty")) <= 0:
            errors.append(f"Не заповнено колонку „Кількість“ у рядку {no} списку „Послуги“")
        item = frappe.db.get_value("Item", row.item, ["item_name", "item_type"], as_dict=True)
        if item and item.item_type not in SERVICE_TYPES:
            errors.append(f"Номенклатура „{item.item_name}“ (рядок {no}) не є послугою або роботою")


def _warn_prices(rows):
    for no, row in enumerate(rows, start=1):
        if row.get("item") and not pricing._dec(row.get("price")):
            frappe.msgprint(f"У рядку {no} не вказано ціну", indicator="orange")


def _check_currency(doc, errors):
    if not doc.get("contract"):
        return
    currency = frappe.db.get_value("Counterparty Contract", doc.contract, "settlement_currency")
    if currency and currency != doc.get("currency"):
        errors.append("Валюта документа не збігається з валютою договору")


def _balance(doc, order, item, variant):
    """Balance of the register of customer orders without the movements of this document, in base units."""
    conditions = [
        "`organization` = %(organization)s",
        "`customer_order` = %(order)s",
        "`item` = %(item)s",
        "(`item_variant` IS NULL OR `item_variant` = '')" if not variant else "`item_variant` = %(variant)s",
    ]
    values = {"organization": doc.get("organization"), "order": order, "item": item, "variant": variant}
    if doc.get("name"):
        conditions.append("(`registrar` IS NULL OR `registrar` != %(own)s OR `registrar_type` != %(own_type)s)")
        values.update(own=doc.name, own_type=doc.doctype)
    rows = frappe.db.sql(
        f"select coalesce(sum(`qty`), 0) from `tab{REGISTER}` where {' and '.join(conditions)}", values
    )
    return flt(rows[0][0]) if rows else 0.0


def _warn_order_balance(doc, rows):
    """A quantity above the balance of the order is a warning (регістр-замовлення-покупців.md › Контроль)."""
    used = {}
    for no, row in enumerate(rows, start=1):
        if not row.get("row_order") or not row.get("item"):
            continue
        key = (row.row_order, row.item, row.get("item_variant") or None)
        factor = flt(row.get("conversion_factor")) or 1.0
        if key not in used:
            used[key] = (_balance(doc, *key), 0.0)
        balance, spent = used[key]
        need = flt(row.get("qty")) * factor
        if spent + need > balance + 1e-9:
            left = balance - spent
            frappe.msgprint(
                f"Кількість у рядку {no} перевищує залишок за замовленням ({_number(left / factor)})",
                indicator="orange",
            )
        used[key] = (balance, spent + need)


def collect_errors(doc) -> list[str]:
    rows = list(doc.get(TABLE) or [])
    errors: list[str] = []
    if not rows:
        errors.append("Не заповнено список „Послуги“")
    else:
        _check_rows(rows, errors)
        _warn_prices(rows)
    _check_currency(doc, errors)
    _check_period(doc, errors)
    return errors


def _run(doc):
    errors = collect_errors(doc)
    if errors:
        frappe.throw(errors, as_list=True)
    _warn_order_balance(doc, list(doc.get(TABLE) or []))


@post_check
def check_post(doc):
    _run(doc)


@save_check
def check_posted_edit(doc):
    """Editing a posted document in place: the same checks with the same texts."""
    before = doc.get_doc_before_save() if hasattr(doc, "get_doc_before_save") else None
    if before is not None and before.docstatus == 1 and doc.docstatus == 1:
        _run(doc)


def check_unpost(doc):
    """Unposting in a closed period is refused with the short text."""
    errors: list[str] = []
    _check_period(doc, errors, with_date=False)
    if errors:
        frappe.throw(errors, as_list=True)
