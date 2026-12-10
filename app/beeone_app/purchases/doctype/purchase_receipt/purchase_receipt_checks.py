# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Purchase Receipt: checks on save and on posting (ZAK-027).

Source of truth: docs/закупівлі/прибуткова-накладна.md («Перевірки при записі і проведенні», «Поведінка полів»,
«Скасування проведення і повторне проведення»). The texts of the messages are the texts of the docs.
"""

from decimal import Decimal

import frappe
from frappe.utils import flt, getdate

from beeone_app.company.settings import is_enabled
from beeone_app.core.choice import choice
from beeone_app.purchases import checks_common as common
from beeone_app.purchases import pricing
from beeone_app.purchases.doctype.purchase_receipt.purchase_receipt_references import serial_name, serial_rows

DOCTYPE = "Purchase Receipt"
FROM_SUPPLIER = "from_supplier"
COMMISSION = "commission_receipt"
PROCESSING = "processing_receipt"
KIND_TITLES = {FROM_SUPPLIER: "Від постачальника", COMMISSION: "Прийом на комісію", PROCESSING: "Прийом у переробку"}
KIND_CONTRACTS = {FROM_SUPPLIER: "with_supplier", COMMISSION: "with_consignor", PROCESSING: "other"}
TABLE_TITLES = {"expenses": "Витрати", "assets": "Майно"}
HEADER_LABELS = {
    "organization": "Організація",
    "counterparty": "Постачальник",
    "contract": "Договір",
    "warehouse": "Склад",
    "department": "Підрозділ",
    "currency": "Валюта документа",
    "supplier_number": "Номер накладної постачальника",
    "supplier_date": "Дата накладної постачальника",
}
USED_MESSAGE = "Запаси за документом уже використано"
check_period = common.check_period


def kind(doc) -> str:
    return doc.get("operation_kind") or FROM_SUPPLIER


def _rows(doc, table="inventory"):
    return list(doc.get(table) or [])


def _title(doctype, name, field="title"):
    return common.title(doctype, name, field)


def _item(item):
    return frappe.db.get_value(
        "Item", item, ["item_type", "item_name", "use_variants", "use_serial_numbers", "stock_uom"], as_dict=True
    )


def _missing(column, no, table="Запаси"):
    frappe.throw(f"Не заповнено колонку „{column}“ у рядку {no} списку „{table}“", frappe.MandatoryError)


def check_required_columns(doc):
    """`item`, `vat_rate` of the rows with the texts of the docs instead of the platform ones."""
    for no, row in enumerate(_rows(doc), start=1):
        if not row.get("item"):
            _missing("Номенклатура", no)
    for no, row in enumerate(_rows(doc), start=1):
        if not row.get("vat_rate"):
            _missing("Ставка ПДВ", no)
    for no, row in enumerate(_rows(doc, "expenses"), start=1):
        if not row.get("expense_item"):
            frappe.throw(f"Не заповнено послугу в рядку {no}", frappe.MandatoryError)
    for no, row in enumerate(_rows(doc, "expenses"), start=1):
        if not row.get("income_expense_item"):
            frappe.throw(f"Вкажіть статтю витрат у рядку {no}", frappe.MandatoryError)
    for no, row in enumerate(_rows(doc, "assets"), start=1):
        if not row.get("asset"):
            frappe.throw(f"Не заповнено майно в рядку {no}", frappe.MandatoryError)


# ---------------------------------------------------------------- the order, the tax invoice, the duplicate


def _check_supplier_order(doc, order, row_no=None, item=None):
    values = frappe.db.get_value(
        "Supplier Order", order, ["counterparty", "organization"], as_dict=True
    )
    if values and (values.counterparty != doc.get("counterparty") or values.organization != doc.get("organization")):
        frappe.throw(f"Замовлення „{order}“ належить іншому контрагенту або організації")
    if item and not frappe.db.exists("Supplier Order Item", {"parent": order, "parenttype": "Supplier Order", "item": item}):
        frappe.throw(f"Замовлення „{order}“ не містить номенклатури „{common.item_title(item)}“")


def _check_incoming_tax_invoice(doc):
    invoice = doc.get("incoming_tax_invoice")
    if not invoice:
        return
    values = frappe.db.get_value("Incoming Tax Invoice", invoice, ["counterparty", "organization"], as_dict=True)
    if values and values.counterparty != doc.get("counterparty"):
        frappe.throw(f"Податкова накладна „{invoice}“ належить іншому контрагенту")
    if values and values.organization != doc.get("organization"):
        frappe.throw(f"Податкова накладна „{invoice}“ належить іншій організації")


def _warn_duplicate(doc):
    number, date = doc.get("supplier_number"), doc.get("supplier_date")
    if not number or not date or not doc.get("counterparty"):
        return
    filters = {"counterparty": doc.counterparty, "supplier_number": number, "supplier_date": date, "docstatus": ["<", 2]}
    if doc.get("name"):
        filters["name"] = ["!=", doc.name]
    if frappe.db.exists(DOCTYPE, filters):
        frappe.msgprint("Накладну з таким номером уже внесено", indicator="orange")


# ---------------------------------------------------------------- checks on save


def _check_header(doc):
    common.require_fields(doc, HEADER_LABELS)
    operation = kind(doc)
    if operation == COMMISSION and not is_enabled("use_commission_in"):
        frappe.throw("Вид операції „Прийом на комісію“ недоступний")
    if operation == PROCESSING and not is_enabled("use_production"):
        frappe.throw("Вид операції „Прийом у переробку“ недоступний")
    common.check_contract(doc, KIND_CONTRACTS.get(operation, "with_supplier"), KIND_TITLES.get(operation))
    common.check_price_type(doc)
    common.check_rate(doc)
    common.check_business_units(doc, "warehouse")
    if doc.get("supplier_order"):
        _check_supplier_order(doc, doc.supplier_order)
    _check_incoming_tax_invoice(doc)
    for table, title in TABLE_TITLES.items():
        unavailable = operation != FROM_SUPPLIER or (table == "assets" and not is_enabled("use_fixed_assets"))
        if unavailable and _rows(doc, table):
            frappe.throw(f"Для виду „{KIND_TITLES.get(operation, operation)}“ ТЧ „{title}“ недоступна")
    _warn_duplicate(doc)


def _check_inventory_row(doc, row, no):
    item = row.get("item")
    if not item:
        return
    values = _item(item)
    if not values or values.item_type != "stock":
        frappe.throw(f"Номенклатура „{common.item_title(item)}“ (рядок {no}) не може бути в надходженні")
    name = values.item_name or item
    common.check_variant(row, item, no)
    batch = row.get("batch")
    if batch and frappe.db.get_value("Item Batch", batch, "item") != item:
        frappe.throw(f"Партія „{_title('Item Batch', batch, 'batch_no')}“ не належить номенклатурі „{name}“ (рядок {no})")
    bin_ = row.get("bin")
    if bin_ and frappe.db.get_value("Storage Bin", bin_, "warehouse") != doc.get("warehouse"):
        frappe.throw(
            f"Комірка „{_title('Storage Bin', bin_, 'code')}“ не належить складу „{_title('Business Unit', doc.get('warehouse'))}“ (рядок {no})"
        )
    common.check_unit(row, item, no)
    common.check_amount(row, no)
    if row.get("row_supplier_order"):
        _check_supplier_order(doc, row.row_supplier_order, no, item)
    order = row.get("row_customer_order")
    if order and not common.customer_order_contains(order, item):
        frappe.throw(f"Замовлення „{order}“ не містить номенклатури „{name}“ (рядок {no})")


def _check_expense_row(doc, row, no):
    item = row.get("expense_item")
    if item and frappe.db.get_value("Item", item, "item_type") != "service":
        frappe.throw(f"Номенклатура „{common.item_title(item)}“ (рядок {no}) не є послугою")
    common.check_amount(row, no)
    expense = row.get("income_expense_item")
    if expense:
        values = frappe.db.get_value("Income Expense Item", expense, ["item_kind", "is_group"], as_dict=True)
        if values and (values.item_kind != "expense" or values.is_group):
            frappe.throw(f"Стаття „{_title('Income Expense Item', expense)}“ не є статтею витрат (рядок {no})")


def _check_asset_row(doc, row, no):
    asset = row.get("asset")
    if asset and frappe.db.get_value("Fixed Asset", asset, "asset_state") not in (None, "not_accepted"):
        frappe.throw(f"Майно „{_title('Fixed Asset', asset)}“ уже прийнято до обліку (рядок {no})")
    if flt(row.get("amount")) < 0:
        frappe.throw(f"Вартість майна в рядку {no} не може бути від'ємною")


def _check_serial_rows(doc):
    """The serial rows refer to the rows of «Запаси» with the serial accounting; a number is not repeated in the document."""
    rows = _rows(doc)
    seen = set()
    for serial in _rows(doc, "serial_numbers"):
        number = int(serial.get("inventory_row") or 0)
        if number < 1 or number > len(rows):
            frappe.throw(f"Рядок {number} відсутній у списку „Запаси“")
        row = rows[number - 1]
        if row.get("item") and not frappe.db.get_value("Item", row.item, "use_serial_numbers"):
            frappe.throw(f"Номенклатура „{common.item_title(row.item)}“ (рядок {number}) без серійного обліку")
        text = str(serial.get("serial_text") or "").strip()
        key = (row.get("item"), row.get("item_variant") or None, text)
        if text and key in seen:
            frappe.throw(f"Серійний номер „{text}“ повторюється в документі")
        seen.add(key)


def run_save_checks(doc):
    _check_header(doc)
    for no, row in enumerate(_rows(doc), start=1):
        _check_inventory_row(doc, row, no)
    for no, row in enumerate(_rows(doc, "expenses"), start=1):
        _check_expense_row(doc, row, no)
    for no, row in enumerate(_rows(doc, "assets"), start=1):
        _check_asset_row(doc, row, no)
    _check_serial_rows(doc)


# ---------------------------------------------------------------- checks on posting


def _number(value) -> str:
    number = Decimal(str(value)).normalize()
    return format(number.quantize(Decimal(1)) if number == number.to_integral_value() else number, "f")


def _order_remainders(doc) -> dict:
    """{(order, item, variant): balance of the register «Замовлення постачальникам» without this document}."""
    keys = {}
    for row in _rows(doc):
        order = row.get("row_supplier_order") or doc.get("supplier_order")
        if order and row.get("item"):
            keys[(order, row.item, row.get("item_variant") or None)] = None
    for key in keys:
        order, item, variant = key
        result = frappe.db.sql(
            'SELECT coalesce(sum("qty"), 0) FROM "tabSupplier Orders Register" WHERE "supplier_order" = %s AND "item" = %s '
            'AND coalesce("item_variant", \'\') = %s AND NOT ("registrar_type" = %s AND "registrar" = %s)',
            (order, item, variant or "", DOCTYPE, doc.get("name") or ""),
        )
        keys[key] = Decimal(str(result[0][0] or 0))
    return keys


def _check_order_remainder(doc):
    """The quantity of a row does not exceed the remainder of the order (a warning)."""
    remainders = _order_remainders(doc)
    for no, row in enumerate(_rows(doc), start=1):
        order = row.get("row_supplier_order") or doc.get("supplier_order")
        if not order or not row.get("item"):
            continue
        key = (order, row.item, row.get("item_variant") or None)
        qty = pricing._dec(row.get("qty")) * pricing._dec(row.get("conversion_factor") or 1)
        if qty > remainders[key] + Decimal("0.0000005"):
            frappe.msgprint(f"Кількість у рядку {no} перевищує залишок за замовленням ({_number(max(remainders[key], 0))})", indicator="orange")
        remainders[key] -= qty


def _check_serials_on_post(doc):
    rows = _rows(doc)
    counts: dict = {}
    for row, text, serial in serial_rows(doc):
        counts.setdefault(id(row), []).append(text)
        name = serial_name(row.get("item"), row.get("item_variant") or None, text)
        if name and _serial_in_stock(name, doc):
            frappe.throw(f"Серійний номер „{text}“ уже є на складі")
    if not is_enabled("use_serial_numbers"):
        return
    for no, row in enumerate(rows, start=1):
        if not row.get("item") or not frappe.db.get_value("Item", row.item, "use_serial_numbers"):
            continue
        need = pricing._dec(row.get("qty")) * pricing._dec(row.get("conversion_factor") or 1)
        have = len(counts.get(id(row), []))
        if need != have:
            frappe.throw(f"Для „{common.item_title(row.item)}“ (рядок {no}) введено {have} серійних номерів із {_number(need)}")


def _serial_in_stock(serial, doc) -> bool:
    """The number is on the stock: the balance of the register «Серійні номери в запасах» without this document is positive."""
    result = frappe.db.sql(
        'SELECT coalesce(sum("qty"), 0) FROM "tabSerial Numbers Stock" WHERE "serial_number" = %s '
        'AND NOT ("registrar_type" = %s AND "registrar" = %s)',
        (serial, DOCTYPE, doc.get("name") or ""),
    )
    return flt(result[0][0]) > 0


def _check_incoming_tax_invoice_amount(doc):
    invoice = doc.get("incoming_tax_invoice")
    if not invoice:
        return
    amount = flt(frappe.db.get_value("Incoming Tax Invoice", invoice, "total_vat"))
    if amount > flt(doc.get("vat_amount")) + 0.005:
        frappe.msgprint("Сума ПДВ податкової накладної перевищує суму ПДВ накладної", indicator="orange")


def run_post_checks(doc):
    operation = kind(doc)
    if not (_rows(doc) or _rows(doc, "expenses") or _rows(doc, "assets")):
        frappe.throw("Не заповнено список „Запаси“", frappe.MandatoryError)
    if operation == COMMISSION and frappe.db.get_value("Counterparty Contract", doc.get("contract"), "contract_kind") != "with_consignor":
        frappe.throw("Для прийому на комісію потрібен договір з комітентом")
    common.check_contract_currency(doc)
    if doc.get("supplier_date") and doc.get("posting_date") and getdate(doc.supplier_date) > getdate(doc.posting_date) \
            and not frappe.flags.get("in_migration_utp"):
        frappe.throw("Дата накладної постачальника не може бути пізніше дати документа")
    if doc.get("supplier_order"):
        state = frappe.db.get_value("Supplier Order", doc.supplier_order, "order_state")
        if frappe.db.get_value("Supplier Order State", state, "state_group") == "canceled":
            frappe.throw(f"Замовлення „{doc.supplier_order}“ скасоване")
    warehouse_uses_bins = bool(doc.get("warehouse")) and bool(frappe.db.get_value("Business Unit", doc.warehouse, "use_bins"))
    for no, row in enumerate(_rows(doc), start=1):
        if not row.get("item"):
            _missing("Номенклатура", no)
        if not pricing._dec(row.get("qty")) > 0:
            _missing("Кількість", no)
        if frappe.db.get_value("Item", row.item, "use_variants") and not row.get("item_variant"):
            _missing("Характеристика", no)
        if warehouse_uses_bins and not row.get("bin"):
            frappe.throw(f"Не заповнено колонку „Комірка“ у рядку {no}", frappe.MandatoryError)
    seen_assets: dict = {}
    for no, row in enumerate(_rows(doc, "expenses"), start=1):
        if not row.get("expense_item"):
            frappe.throw(f"Не заповнено послугу в рядку {no}", frappe.MandatoryError)
        if not row.get("income_expense_item"):
            frappe.throw(f"Вкажіть статтю витрат у рядку {no}", frappe.MandatoryError)
        if not pricing._dec(row.get("qty")) > 0:
            _missing("Кількість", no, "Витрати")
    for no, row in enumerate(_rows(doc, "assets"), start=1):
        if not row.get("asset"):
            frappe.throw(f"Не заповнено майно в рядку {no}", frappe.MandatoryError)
        if row.asset in seen_assets:
            frappe.throw(f"Майно „{_title('Fixed Asset', row.asset)}“ уже є в рядку {seen_assets[row.asset]}")
        seen_assets[row.asset] = no
        if not pricing._dec(row.get("amount")) > 0:
            frappe.throw(f"Вкажіть вартість майна в рядку {no}")
    _check_serials_on_post(doc)
    _check_order_remainder(doc)
    for no, row in enumerate(_rows(doc), start=1):
        if not pricing._dec(row.get("price")):
            frappe.msgprint(f"У рядку {no} не вказано ціну", indicator="orange")
    for table in ("expenses",):
        for no, row in enumerate(_rows(doc, table), start=1):
            if not pricing._dec(row.get("price")):
                frappe.msgprint(f"У рядку {no} не вказано ціну", indicator="orange")
    _check_incoming_tax_invoice_amount(doc)
    if operation == FROM_SUPPLIER and doc.get("register_supplier_prices") and not doc.get("counterparty_price_type"):
        frappe.msgprint("Не вказано вид цін контрагента: ціни постачальника не буде оновлено", indicator="blue")


# ---------------------------------------------------------------- unposting


def check_not_used(movements):
    """Unposting or lowering a posted receipt: the balance of its keys is not below 0, else the stock is already used."""
    # документ з 1С (перенесення й обмін): 1С — головна для своїх документів, зміна в ній уже використаних запасів дозволена
    if frappe.flags.get("in_migration_utp"):
        return
    for register, dimensions in (
        ("Stock", ("organization", "warehouse", "item", "item_variant", "batch")),
        ("Stock In Warehouses", ("organization", "warehouse", "bin", "item", "item_variant", "batch")),
    ):
        keys = {tuple((row.get(d) or None) for d in dimensions) for row in movements.get(register) or []}
        for values in keys:
            where, args = [], []
            for field, value in zip(dimensions, values, strict=True):
                if value:
                    where.append(f'"{field}" = %s')
                    args.append(value)
                else:
                    where.append(f"coalesce(\"{field}\", '') = ''")
            if register == "Stock":
                where.append("coalesce(\"customer_order\", '') = '' and coalesce(\"production_order\", '') = ''")
            result = frappe.db.sql(f'select coalesce(sum("qty"), 0) from "tab{register}" where {" and ".join(where)}', args)  # noqa: S608
            if flt(result[0][0]) < -1e-9:
                frappe.throw(USED_MESSAGE)


@choice(DOCTYPE, "inventory.item", message="Номенклатура „{значення}“ не може бути в надходженні")
def inventory_item_choice(doc, row=None):
    return {"is_group": 0, "disabled": 0, "item_type": "stock"}


@choice(DOCTYPE, "expenses.expense_item", message="Номенклатура „{значення}“ не є послугою")
def expense_item_choice(doc, row=None):
    return {"is_group": 0, "disabled": 0, "item_type": "service"}
