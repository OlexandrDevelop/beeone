# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Customer Order: checks on posting and unposting (PRD-027).

Source of truth: docs/продажі/замовлення-покупця.md (section «Перевірки при записі і проведенні»).
The columns `item` and `vat_rate` are mandatory in the child table, so their check with the text of the docs
runs before the platform check, at `before_validate` (`check_required_columns`).
"""

from decimal import Decimal

import frappe
from frappe.beeone.registers import posting

from beeone_app.inventory import stock_queries
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_order.customer_order_registry import post_check
from beeone_app.sales.platform import CREDIT_LIMIT_OVERRIDE_ROLE

STATE = "Customer Order State"
PERIOD_MESSAGE = "Дата документа в закритому періоді"
BLOCK_MODE = "Заборона"


def _fmt(value) -> str:
    number = Decimal(str(value or 0)).normalize()
    return format(number.quantize(Decimal(1)) if number == number.to_integral_value() else number, "f")


def _canceled(doc) -> bool:
    return bool(doc.get("order_state")) and frappe.db.get_value(STATE, doc.order_state, "state_group") == "canceled"


def _is_work_order(doc):
    return doc.get("operation_kind") == "work_order"


def _rows(doc):
    """Rows of the order: the tables «Товари» and «Послуги», for a work order the works and the materials."""
    if _is_work_order(doc):
        return list(doc.get("works") or []) + list(doc.get("materials") or [])
    return pricing.sale_rows(doc)


LIST_NAMES = {pricing.TABLE: "Товари", pricing.SERVICES: "Послуги"}


def numbered_rows(doc):
    """[(list name, row number in its list, row)] of the order of sale: «Товари», then «Послуги» (T-2755)."""
    if _is_work_order(doc):
        return [(LIST_NAMES[pricing.TABLE], no, row) for no, row in enumerate(_rows(doc), start=1)]
    return [
        (LIST_NAMES[table], no, row)
        for table in pricing.SALE_TABLES
        for no, row in enumerate(doc.get(table) or [], start=1)
    ]


def _missing(column, no, list_name=LIST_NAMES[pricing.TABLE]):
    frappe.throw(f"Не заповнено колонку „{column}“ у рядку {no} списку „{list_name}“")


def check_required_columns(doc):
    """`item` of every row: the text of the docs instead of the platform one (`vat_rate`: customer_order_line_columns_checks.py) (not for the canceled state)."""
    if _canceled(doc):
        return
    for list_name, no, row in numbered_rows(doc):
        if not row.get("item"):
            _missing("Номенклатура", no, list_name)


def _check_rows(doc):
    rows = numbered_rows(doc)
    if not rows:
        frappe.throw(
            "Не заповнено списки „Роботи і послуги“ і „Матеріали“"
            if _is_work_order(doc)
            else "Не заповнено списки „Товари“ і „Послуги“"
        )
    for list_name, no, row in rows:
        if not row.item:
            _missing("Номенклатура", no, list_name)
        if pricing._dec(row.qty) <= 0:
            _missing("Кількість", no, list_name)
        if not row.item_variant and frappe.db.get_value("Item", row.item, "use_variants"):
            _missing("Характеристика", no, list_name)
        if not row.vat_rate:
            _missing("Ставка ПДВ", no, list_name)
        if not pricing._dec(row.price):
            frappe.msgprint(f"У рядку {no} списку „{list_name}“ не вказано ціну", indicator="orange")


def _check_reserve(doc):
    needed = {}
    # a service has no reserve: the reserve is in «Товари» (in a work order: the works and the materials)
    rows = _rows(doc) if _is_work_order(doc) else list(doc.get(pricing.TABLE) or [])
    for no, row in enumerate(rows, start=1):
        reserve = pricing._dec(row.get("reserve"))
        if reserve <= 0:
            continue
        item = frappe.db.get_value("Item", row.item, ["item_name", "item_type"], as_dict=True)
        if item.item_type != "stock":
            continue
        if reserve > pricing._dec(row.qty):
            frappe.throw(f"Резерв у рядку {no} перевищує кількість")
        key = (row.item, row.item_variant or "", row.get("batch") or "")
        base = reserve * pricing._dec(row.conversion_factor or 1)
        needed[key] = (item.item_name, needed.get(key, (None, Decimal(0)))[1] + base)
    if not needed:
        return
    if not doc.reserve_warehouse:
        frappe.throw("Не заповнено поле „Склад резерву“")
    title = frappe.db.get_value("Business Unit", doc.reserve_warehouse, "title") or doc.reserve_warehouse
    for (item, variant, batch), (item_name, qty) in needed.items():
        free = stock_queries.free_balance(doc.organization, doc.reserve_warehouse, item, variant, batch)[0]
        if Decimal(str(free or 0)) < qty:
            frappe.throw(
                f"Недостатньо вільного залишку „{item_name}“ на складі „{title}“: потрібно {_fmt(qty)}, вільно {_fmt(free)}"
            )


def _check_currency(doc):
    if not doc.contract:
        return
    if frappe.db.get_value("Counterparty Contract", doc.contract, "settlement_currency") != doc.currency:
        frappe.throw("Валюта документа не збігається з валютою договору")


def _debt(contract) -> Decimal:
    rows = frappe.db.sql(
        'SELECT SUM("amount_currency") FROM "tabCustomer Settlements" WHERE "contract" = %s AND "settlement_type" = %s',
        (contract, "debt"),
    )
    return Decimal(str(rows[0][0] or 0)) if rows else Decimal(0)


def _may_override() -> bool:
    """The right «Відвантаження понад ліміт» must be granted to the user: Administrator does not get it implicitly."""
    return bool(
        frappe.db.exists(
            "Has Role",
            {"parent": frappe.session.user, "parenttype": "User", "role": CREDIT_LIMIT_OVERRIDE_ROLE},
        )
    )


def _check_credit_limit(doc):
    if not doc.contract:
        return
    contract = frappe.db.get_value(
        "Counterparty Contract", doc.contract, ["contract_name", "credit_limit"], as_dict=True
    )
    limit = Decimal(str(contract.credit_limit or 0))
    if limit <= 0:
        return
    debt = _debt(doc.contract)
    if debt + pricing._dec(doc.document_amount) <= limit:
        return
    from beeone_app.company.settings import get_setting

    currency = doc.currency
    message = (
        f"Перевищено ліміт заборгованості за договором „{contract.contract_name or doc.contract}“: "
        f"борг {_fmt(debt)} {currency}, ліміт {_fmt(limit)} {currency}"
    )
    if get_setting("credit_limit_control") == BLOCK_MODE and not _may_override():
        frappe.throw(message)
    frappe.msgprint(message, indicator="orange")


def check_period(doc):
    if posting.period_locked(doc):
        frappe.throw(PERIOD_MESSAGE)


@post_check
def check_post(doc):
    check_period(doc)
    _check_currency(doc)
    if _canceled(doc):
        return
    _check_rows(doc)
    _check_reserve(doc)
    _check_credit_limit(doc)
