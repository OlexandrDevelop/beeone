# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Supplier Order: checks on save and on posting, state machine and field locks (ZAK-007).

Source of truth: docs/закупівлі/замовлення-постачальнику.md («Перевірки при записі і проведенні», «Поведінка полів»,
«Статуси», «Скасування проведення і повторне проведення»). The texts of the messages are the texts of the docs.
"""

from decimal import Decimal

import frappe
from frappe.utils import cstr, flt, getdate

from beeone_app.core.choice import choice
from beeone_app.purchases import checks_common as common
from beeone_app.purchases import pricing
from beeone_app.purchases.platform import STATUS_MACHINES

DOCTYPE = "Supplier Order"
STATE = "Supplier Order State"
FIELD = "order_state"
REGISTER = "Supplier Orders Register"
ORDER_TYPES = ("stock", "service")
LIST = "Запаси"
HEADER_LABELS = {
    "organization": "Організація",
    "counterparty": "Постачальник",
    "contract": "Договір",
    "currency": "Валюта документа",
    "order_state": "Стан замовлення",
    "receipt_warehouse": "Склад отримання",
    "department": "Підрозділ",
}
CALENDAR_PERCENT_MESSAGE = "Сума відсотків оплати має дорівнювати 100 %"
CALENDAR_AMOUNT_MESSAGE = "Сума оплат не дорівнює сумі документа"
PERIOD_MESSAGE = common.PERIOD_MESSAGE
check_period = common.check_period

# fields of the rows calculated from the others: they never count as an edit by themselves
DERIVED = {"amount", "total", "vat_amount", "idx", "name", "payment_amount", "payment_vat_amount"}
SKIP_TYPES = ("Section Break", "Column Break", "Tab Break", "HTML", "Button", "Heading", "Table", "Table MultiSelect")
NUMERIC = ("Float", "Currency", "Int", "Percent", "Check")


def _rows(doc):
    return list(doc.get("inventory") or [])


def group_of(state):
    return frappe.db.get_value(STATE, state, "state_group") if state else None


def state_group(doc):
    return group_of(doc.get(FIELD))


# ---------------------------------------------------------------- state machine


def _machine() -> dict:
    return STATUS_MACHINES[DOCTYPE]["transitions"]


def _state_title(state):
    return frappe.db.get_value(STATE, state, "title") or state


def _roles_allowed(rule, roles) -> bool:
    needed = set(rule.get("roles") or ())
    return not needed or bool(needed & set(roles or ()))


def transition_allowed(from_state, to_state, roles) -> bool:
    """May a user with `roles` move an order from the state `from_state` to `to_state`."""
    source, target = group_of(from_state), group_of(to_state)
    if not target:
        return False
    if source == target:
        return True
    rule = _machine().get((source, target))
    return rule is not None and _roles_allowed(rule, roles)


def allowed_groups(group, roles) -> list:
    groups = [group]
    for (source, target), rule in _machine().items():
        if source == group and _roles_allowed(rule, roles):
            groups.append(target)
    return groups


@choice(DOCTYPE, FIELD, message="Стан „{значення}“ недоступний для вибору")
def order_state_choice(doc, row=None):
    stored = frappe.db.get_value(DOCTYPE, doc.get("name"), FIELD) if doc.get("name") else None
    group = group_of(stored or doc.get(FIELD))
    return {"state_group": ["in", allowed_groups(group, frappe.get_roles())]} if group else {}


def _same(field, a, b) -> bool:
    return flt(a) == flt(b) if field.fieldtype in NUMERIC else cstr(a) == cstr(b)


def _row_changes(meta, before, after) -> bool:
    return any(
        not _same(field, before.get(field.fieldname), after.get(field.fieldname))
        for field in meta.fields
        if field.fieldtype not in SKIP_TYPES and field.fieldname not in DERIVED
    )


def _table_changed(doc, before, table) -> bool:
    old = {row.name: row for row in before.get(table) or []}
    rows = doc.get(table) or []
    if len(rows) != len(old) or any(row.get("name") not in old for row in rows):
        return True
    meta = frappe.get_meta(frappe.get_meta(DOCTYPE).get_field(table).options)
    return any(_row_changes(meta, old[row.name], row) for row in rows)


def _header_changed(doc, before) -> bool:
    meta = frappe.get_meta(DOCTYPE)
    for field in meta.fields:
        if field.fieldtype in SKIP_TYPES or field.fieldname in (FIELD, "comment") or field.fieldname in DERIVED:
            continue
        if not _same(field, before.get(field.fieldname), doc.get(field.fieldname)):
            return True
    return any(_table_changed(doc, before, f.fieldname) for f in meta.fields if f.fieldtype == "Table")


def check_state(doc):
    """Validate a change of the state and lock the fields by the group of the stored state («Завершене», «Скасоване»:
    only the state and the comment)."""
    before = doc.get_doc_before_save() if not doc.is_new() else None
    if before is None:
        return
    old, new = before.get(FIELD), doc.get(FIELD)
    if old and new and old != new and not transition_allowed(old, new, frappe.get_roles()):
        frappe.throw(f"Перехід зі стану „{_state_title(old)}“ у „{_state_title(new)}“ недоступний")
    if group_of(old) in ("completed", "canceled") and _header_changed(doc, before):
        frappe.throw(f"У стані „{_state_title(old)}“ можна змінювати лише стан і коментар")


# ---------------------------------------------------------------- received quantity


def _number(value) -> str:
    number = Decimal(str(value)).normalize()
    return format(number.quantize(Decimal(1)) if number == number.to_integral_value() else number, "f")


def received(doc) -> dict:
    """{(item, variant, customer order): received base quantity}: what other registrars took away from the order."""
    if not doc.get("name"):
        return {}
    rows = frappe.db.sql(
        'SELECT "item", "item_variant", "customer_order", "qty" FROM "tabSupplier Orders Register" '
        'WHERE "supplier_order" = %s AND NOT ("registrar_type" = %s AND "registrar" = %s)',
        (doc.name, doc.doctype, doc.name),
    )
    result: dict = {}
    for item, variant, customer_order, qty in rows:
        key = (item, variant or None, customer_order or None)
        result[key] = result.get(key, Decimal(0)) - Decimal(str(qty or 0))
    return {key: qty for key, qty in result.items() if qty}


def ordered_lines(doc):
    """[(row number, row, base quantity)] of the rows that the order puts into the register."""
    result = []
    for no, row in enumerate(_rows(doc), start=1):
        qty = pricing._dec(row.get("qty")) * pricing._dec(row.get("conversion_factor") or 1)
        if row.get("item") and qty > 0:
            result.append((no, row, qty))
    return result


def ordered(doc) -> dict:
    result: dict = {}
    for _no, row, qty in ordered_lines(doc):
        key = (row.item, row.get("item_variant") or None, row.get("row_customer_order") or None)
        result[key] = result.get(key, Decimal(0)) + qty
    return result


def _collapse(values: dict) -> dict:
    """{(item, variant): quantity}: the customer order of the receipt row may differ from the one of the order row."""
    result: dict = {}
    for (item, variant, _order), qty in values.items():
        result[(item, variant)] = result.get((item, variant), Decimal(0)) + qty
    return result


def check_received_quantity(doc):
    """A posted order cannot get fewer units of an item than were already received."""
    if doc.docstatus != 1 or doc.is_new():
        return
    done = _collapse(received(doc))
    if not done:
        return
    total = _collapse(ordered(doc))
    for key, qty in done.items():
        if total.get(key, Decimal(0)) < qty:
            number = next((no for no, row, _q in ordered_lines(doc) if (row.item, row.get("item_variant") or None) == key), 1)
            frappe.throw(f"Кількість у рядку {number} менша за вже отриману ({_number(qty)})")


def warn_if_received(doc):
    """On unposting: tell that the receipts of the order become incorrect (the unposting is allowed)."""
    if received(doc):
        frappe.msgprint("За замовленням є надходження; після скасування проведення воно стане некоректним", indicator="orange")


# ---------------------------------------------------------------- checks on save


def _missing(column, no):
    frappe.throw(f"Не заповнено колонку „{column}“ у рядку {no} списку „{LIST}“", frappe.MandatoryError)


def check_required_columns(doc):
    """`item`, `qty` and `vat_rate` of every row with the texts of the docs instead of the platform ones; not for the state
    «Скасоване» (such an order is not posted into the registers)."""
    if state_group(doc) == "canceled":
        return
    for no, row in enumerate(_rows(doc), start=1):
        if not row.get("item"):
            _missing("Номенклатура", no)
    for no, row in enumerate(_rows(doc), start=1):
        if not row.get("vat_rate"):
            _missing("Ставка ПДВ", no)


def _check_header(doc):
    common.require_fields(doc, HEADER_LABELS)
    common.check_contract(doc, "with_supplier")
    common.check_price_type(doc)
    common.check_rate(doc)
    common.check_business_units(doc, "receipt_warehouse")
    bank_account = doc.get("bank_account")
    if bank_account:
        owner = frappe.db.get_value("Bank Account", bank_account, ["owner_doctype", "owner"], as_dict=True)
        if owner and (owner.owner_doctype != "Organization" or owner.owner != doc.get("organization")):
            frappe.throw("Банківський рахунок не належить організації")
    posting = getdate(doc.posting_date) if doc.get("posting_date") else None
    if doc.get("receipt_date") and posting and getdate(doc.receipt_date) < posting:
        frappe.throw("Дата отримання не може бути раніше дати замовлення")
    order = doc.get("customer_order")
    if order and _order_changed(doc):
        group = frappe.db.get_value("Customer Order State", frappe.db.get_value("Customer Order", order, "order_state"), "state_group")
        if group in ("completed", "canceled"):
            frappe.throw(f"Замовлення „{order}“ закрите або скасоване")


def _order_changed(doc) -> bool:
    if doc.is_new():
        return True
    before = doc.get_doc_before_save()
    return before is None or before.get("customer_order") != doc.get("customer_order")


def _check_row(doc, row, no):
    item = row.get("item")
    if not item:
        return
    values = frappe.db.get_value("Item", item, ["item_type", "item_name", "use_variants"], as_dict=True)
    if not values or values.item_type not in ORDER_TYPES:
        frappe.throw(f"Номенклатура „{common.item_title(item)}“ (рядок {no}) не може бути в замовленні постачальнику")
    common.check_variant(row, item, no)
    common.check_unit(row, item, no)
    common.check_amount(row, no)
    posting = getdate(doc.posting_date) if doc.get("posting_date") else None
    if row.get("row_receipt_date") and posting and getdate(row.row_receipt_date) < posting:
        frappe.throw(f"Дата отримання в рядку {no} не може бути раніше дати замовлення")
    order = row.get("row_customer_order")
    if order and not common.customer_order_contains(order, item):
        frappe.throw(f"Замовлення „{order}“ не містить номенклатури „{common.item_title(item)}“ (рядок {no})")


def run_save_checks(doc):
    _check_header(doc)
    for no, row in enumerate(_rows(doc), start=1):
        _check_row(doc, row, no)
    check_received_quantity(doc)


def check_calendar_rows(doc):
    """The rows of the payment calendar (А4з has been counted): not before the date of the document, 0 < % ≤ 100, amount > 0."""
    if not doc.get("use_payment_calendar"):
        return
    posting = getdate(doc.posting_date) if doc.get("posting_date") else None
    for row in doc.get("payment_calendar") or []:
        if posting and row.payment_date and getdate(row.payment_date) < posting:
            frappe.throw("Дата оплати не може бути раніше дати документа")
        percent = pricing._dec(row.payment_percent)
        if not 0 < percent <= pricing.HUNDRED:
            frappe.throw("Відсоток оплати має бути в межах від 0 до 100")
        if pricing._dec(row.payment_amount) <= 0 and pricing._dec(doc.document_amount) > 0:
            frappe.throw("Сума оплати має бути більшою за нуль")


# ---------------------------------------------------------------- checks on posting


def run_post_checks(doc):
    rows = _rows(doc)
    if not rows:
        frappe.throw(f"Не заповнено список „{LIST}“", frappe.MandatoryError)
    for no, row in enumerate(rows, start=1):
        if not row.get("item"):
            _missing("Номенклатура", no)
        if not pricing._dec(row.get("qty")) > 0:
            _missing("Кількість", no)
        if not row.get("vat_rate"):
            _missing("Ставка ПДВ", no)
        variant_required = frappe.db.get_value("Item", row.item, "use_variants") and not row.get("item_variant")
        if variant_required:
            _missing("Характеристика", no)
    common.check_contract_currency(doc)
    for no, row in enumerate(rows, start=1):
        if not pricing._dec(row.get("price")):
            frappe.msgprint(f"У рядку {no} не вказано ціну", indicator="orange")
    _check_calendar_totals(doc)


def _check_calendar_totals(doc):
    if not doc.get("use_payment_calendar"):
        return
    rows = list(doc.get("payment_calendar") or [])
    if not rows:
        return
    if sum((pricing._dec(row.payment_percent) for row in rows), Decimal(0)) != pricing.HUNDRED:
        frappe.throw(CALENDAR_PERCENT_MESSAGE)
    if sum((pricing._dec(row.payment_amount) for row in rows), Decimal(0)) != pricing._dec(doc.document_amount):
        frappe.throw(CALENDAR_AMOUNT_MESSAGE)
