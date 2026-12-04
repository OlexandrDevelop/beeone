# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Purchases: checks shared by the Supplier Order and the Purchase Receipt.

Source of truth: «Перевірки при записі і проведенні» and «Поведінка полів» of docs/закупівлі/замовлення-постачальнику.md and
docs/закупівлі/прибуткова-накладна.md. The texts of the messages are the texts of the docs.
"""

import frappe
from frappe.beeone.registers import posting

PERIOD_MESSAGE = "Дата документа в закритому періоді"
CURRENCY_MESSAGE = "Валюта документа не збігається з валютою договору"
WAREHOUSE_TYPES = ("warehouse", "retail_store")
EPSILON = 1e-9


def get(obj, key, default=None):
    value = obj.get(key) if hasattr(obj, "get") else getattr(obj, key, None)
    return default if value is None else value


def title(doctype, name, field="title"):
    return (frappe.db.get_value(doctype, name, field) if name else None) or name or ""


def item_title(item):
    return frappe.db.get_value("Item", item, "item_name") or item


def require_fields(doc, labels):
    """«Не заповнено поле „{поле}“» for the first empty field of `labels` {fieldname: label}."""
    for field, label in labels.items():
        if not get(doc, field):
            frappe.throw(f"Не заповнено поле „{label}“", frappe.MandatoryError)


def check_period(doc):
    if posting.period_locked(doc):
        frappe.throw(PERIOD_MESSAGE)


def check_contract(doc, kind, operation_title=None):
    """The contract belongs to the counterparty and the organization and has the kind `kind`."""
    contract = get(doc, "contract")
    if not contract:
        return
    values = frappe.db.get_value(
        "Counterparty Contract", contract, ["contract_name", "counterparty", "organization", "contract_kind"], as_dict=True
    )
    if not values:
        return
    name = values.contract_name or contract
    if values.counterparty != get(doc, "counterparty") or values.organization != get(doc, "organization"):
        frappe.throw(f"Договір „{name}“ не належить контрагенту „{title('Counterparty', get(doc, 'counterparty'), 'counterparty_name')}“")
    if values.contract_kind != kind:
        if operation_title:
            frappe.throw(f"Договір „{name}“ не підходить для виду операції „{operation_title}“")
        frappe.throw(f"Договір „{name}“ не належить контрагенту „{title('Counterparty', get(doc, 'counterparty'), 'counterparty_name')}“")


def check_contract_currency(doc):
    contract = get(doc, "contract")
    if not contract:
        return
    currency = frappe.db.get_value("Counterparty Contract", contract, "settlement_currency")
    if currency and currency != get(doc, "currency"):
        frappe.throw(CURRENCY_MESSAGE)


def check_price_type(doc):
    price_type = get(doc, "counterparty_price_type")
    if price_type and frappe.db.get_value("Counterparty Price Type", price_type, "counterparty") != get(doc, "counterparty"):
        frappe.throw(
            f"Вид цін „{title('Counterparty Price Type', price_type)}“ не належить постачальнику "
            f"„{title('Counterparty', get(doc, 'counterparty'), 'counterparty_name')}“"
        )


def check_rate(doc):
    if not float(get(doc, "exchange_rate") or 0) > 0 or not float(get(doc, "exchange_multiplicity") or 0) > 0:
        frappe.throw("Курс і кратність мають бути більшими за нуль")


def check_unit(row, item, no):
    """The unit of the row belongs to the item: its own unit or the base one; the factor is rewritten from the catalog."""
    uom = get(row, "uom")
    if not uom:
        return
    name = item_title(item)
    if get(row, "uom_doctype") == "Item UOM":
        found = frappe.db.get_value("Item UOM", uom, ["item", "conversion_factor"], as_dict=True)
        if not found or found.item != item:
            frappe.throw(f"Одиниця „{title('Item UOM', uom, 'uom_name')}“ не належить номенклатурі „{name}“ (рядок {no})")
        row.conversion_factor = float(found.conversion_factor or 1)
    elif uom != frappe.db.get_value("Item", item, "stock_uom"):
        frappe.throw(f"Одиниця „{uom}“ не належить номенклатурі „{name}“ (рядок {no})")
    else:
        row.conversion_factor = 1


def check_variant(row, item, no):
    variant = get(row, "item_variant")
    if variant and frappe.db.get_value("Item Variant", variant, "item") != item:
        frappe.throw(
            f"Характеристика „{title('Item Variant', variant, 'variant_name')}“ не належить номенклатурі „{item_title(item)}“ (рядок {no})"
        )


def check_amount(row, no):
    """`amount` = round(qty × price, 2); a manual amount gives price = round(amount / qty, 2), so the product may differ
    by half a cent per unit."""
    qty, price = float(get(row, "qty") or 0), float(get(row, "price") or 0)
    if price < 0:
        frappe.throw(f"Ціна в рядку {no} не може бути від'ємною")
    expected = round(qty * price, 2)
    if abs(float(get(row, "amount") or 0) - expected) > 0.005 * max(abs(qty), 1.0) + 0.01 + EPSILON:
        frappe.throw(f"Сума в рядку {no} не дорівнює кількість × ціна")


def check_business_units(doc, warehouse_field, warehouse_label="складом"):
    warehouse = get(doc, warehouse_field)
    if warehouse and frappe.db.get_value("Business Unit", warehouse, "unit_type") not in WAREHOUSE_TYPES:
        frappe.throw(f"Структурна одиниця „{title('Business Unit', warehouse)}“ не є {warehouse_label}")
    department = get(doc, "department")
    if department and frappe.db.get_value("Business Unit", department, "unit_type") != "department":
        frappe.throw(f"Структурна одиниця „{title('Business Unit', department)}“ не є підрозділом")


def customer_order_contains(order, item):
    """Does the Customer Order have the item in its rows."""
    return bool(frappe.db.exists("Customer Order Inventory", {"parent": order, "parenttype": "Customer Order", "item": item}))
