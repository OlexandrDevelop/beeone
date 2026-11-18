# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Stock Transfer document, «Переміщення запасів» (SKL-044): structure, numbering, rights.

Header and row behavior is in stock_transfer_form.py (SKL-045, SKL-046); the checks on save and on posting are here
(SKL-047), the movements are SKL-048, SKL-049.
Source: docs/склад/переміщення-запасів.md («Поведінка полів», «Перевірки при записі і проведенні»).
"""

import frappe
from frappe.beeone.registers import posting
from frappe.utils import getdate

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ПЗ"
TABLE = "inventory"
SERIALS = "serial_numbers"
STOCK_ITEM_TYPES = ("stock", "bundle")
WAREHOUSE_TYPES = ("warehouse", "retail_store")


class StockTransfer(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user


    def validate(self):
        check_save(self)

    def before_submit(self):
        check_post(self)

    def before_cancel(self):
        errors = []
        check_period(self, errors)
        _throw(errors)


# ---------------------------------------------------------------- checks on save and on posting (SKL-047)


def _rows(doc):
    return list(doc.get(TABLE) or [])


def _throw(errors):
    if errors:
        frappe.throw("<br>".join(errors), frappe.ValidationError)


def _number(value):
    from hivefirm.inventory.balances import _number as number

    return number(value)


def _unit(name):
    """(unit_type, title) of a Business Unit."""
    return frappe.db.get_value("Business Unit", name, ["unit_type", "title"]) or (None, None)


def _title(doctype, name):
    return frappe.db.get_value(doctype, name, "title") or name


def _factor(row):
    return float(row.get("conversion_factor") or 1) or 1.0


def _uses_bins(warehouse):
    return bool(warehouse and frappe.db.get_value("Business Unit", warehouse, "use_bins"))


def _check_header(doc, errors):
    from hivefirm.company.settings import is_enabled

    kind = doc.get("operation_kind")
    required = [("organization", "Організація"), ("warehouse_from", "Склад-відправник")]
    if kind == "to_department":
        required += [("department", "Підрозділ-отримувач"), ("expense_item", "Стаття витрат"), ("business_line", "Напрям діяльності")]
    else:
        required.append(("warehouse_to", "Склад-отримувач"))
    for field, label in required:
        if not doc.get(field):
            frappe.throw(f"Не заповнено поле „{label}“", frappe.MandatoryError)

    if kind == "to_retail" and not is_enabled("use_retail"):
        errors.append("Вид операції „У роздрібний магазин“ недоступний: роздрібна торгівля вимкнена")

    unit_type, title = _unit(doc.warehouse_from)
    if unit_type not in WAREHOUSE_TYPES:
        errors.append(f"Структурна одиниця „{title or doc.warehouse_from}“ не є складом")

    if kind == "to_department":
        unit_type, title = _unit(doc.department)
        if unit_type != "department":
            errors.append(f"Структурна одиниця „{title or doc.department}“ не є підрозділом")
        item_kind, item_title = frappe.db.get_value("Income Expense Item", doc.expense_item, ["item_kind", "title"]) or (None, None)
        if item_kind != "expense":
            errors.append(f"Стаття „{item_title or doc.expense_item}“ не є статтею витрат")
        return

    unit_type, title = _unit(doc.warehouse_to)
    if kind == "to_retail" and unit_type != "retail_store":
        errors.append("Для виду „У роздрібний магазин“ склад-отримувач має бути магазином")
    elif unit_type not in WAREHOUSE_TYPES:
        errors.append(f"Структурна одиниця „{title or doc.warehouse_to}“ не є складом")
    elif doc.warehouse_to == doc.warehouse_from:
        rows = _rows(doc)
        if any(not (r.get("bin_from") and r.get("bin_to")) for r in rows):
            errors.append("Склад-отримувач збігається зі складом-відправником")


def _check_bin(doc, row, no, field, warehouse, errors):
    bin_ = row.get(field)
    if not bin_:
        return
    owner = frappe.db.get_value("Storage Bin", bin_, "warehouse")
    if owner != warehouse:
        errors.append(f"Комірка „{_title('Storage Bin', bin_)}“ не належить складу „{_title('Business Unit', warehouse)}“ (рядок {no})")


def _check_row(doc, row, no, errors):
    if not row.get("item"):
        return
    item = frappe.db.get_value("Item", row.item, ["item_name", "item_type"], as_dict=True)
    if not item:
        return
    if item.item_type not in STOCK_ITEM_TYPES:
        errors.append(f"Номенклатура „{item.item_name}“ (рядок {no}) не є запасом")
    if row.get("item_variant") and frappe.db.get_value("Item Variant", row.item_variant, "item") != row.item:
        variant = frappe.db.get_value("Item Variant", row.item_variant, "variant_name") or row.item_variant
        errors.append(f"Характеристика „{variant}“ не належить номенклатурі „{item.item_name}“")
    if row.get("batch"):
        batch_item, batch_no = frappe.db.get_value("Item Batch", row.batch, ["item", "batch_no"]) or (None, None)
        if batch_item != row.item:
            errors.append(f"Партія „{batch_no or row.batch}“ не належить номенклатурі „{item.item_name}“ (рядок {no})")
        elif row.get("batch") not in _batches_with_balance(doc, row):
            errors.append(
                f"Партія „{batch_no or row.batch}“ не має залишку на складі „{_title('Business Unit', doc.warehouse_from)}“ (рядок {no})"
            )
    if row.get("uom_doctype") == "Item UOM" and row.get("uom"):
        values = frappe.db.get_value("Item UOM", row.uom, ["item", "uom", "conversion_factor"], as_dict=True)
        if values:
            if values.item != row.item:
                uom_name = frappe.db.get_value("UOM", values.uom, "uom_name") or values.uom
                errors.append(f"Одиниця „{uom_name}“ не належить номенклатурі „{item.item_name}“ (рядок {no})")
            else:
                row.conversion_factor = values.conversion_factor or 1
    _check_bin(doc, row, no, "bin_from", doc.warehouse_from, errors)
    if doc.get("operation_kind") != "to_department":
        _check_bin(doc, row, no, "bin_to", doc.warehouse_to, errors)


def _batches_with_balance(doc, row):
    result = frappe.db.sql(
        "select batch from `tabStock` where warehouse = %s and item = %s and coalesce(batch, '') <> '' "
        "group by batch having sum(qty) > 0",
        (doc.warehouse_from, row.item),
    )
    return [r[0] for r in result]


def check_save(doc):
    """Save: required header fields by kind, types of the warehouses, ownership of the rows' bins, batch, variant, unit."""
    errors = []
    _check_header(doc, errors)
    for no, row in enumerate(_rows(doc), 1):
        _check_row(doc, row, no, errors)
    _throw(errors)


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


def check_period(doc, errors):
    if not posting.period_locked(doc):
        return
    until = _lock_date(doc)
    errors.append(
        f"Дата документа в закритому періоді (до {until.strftime('%d.%m.%Y')})" if until else "Дата документа в закритому періоді"
    )


def _check_rows(doc, rows, errors):
    for no, row in enumerate(rows, 1):
        if not row.get("item"):
            errors.append(f"Не заповнено колонку „Номенклатура“ у рядку {no} списку „Запаси“")
        if not (row.get("qty") or 0) > 0:
            errors.append(f"Не заповнено колонку „Кількість“ у рядку {no} списку „Запаси“")
        if doc.get("operation_kind") == "to_retail" and not (row.get("retail_price") or 0) > 0:
            errors.append(f"Не вказано роздрібну ціну у рядку {no}")


def _check_bins(doc, rows, errors):
    """Bins are filled for a warehouse with bins; with the same warehouses the bins differ."""
    kind = doc.get("operation_kind")
    for no, row in enumerate(rows, 1):
        if _uses_bins(doc.warehouse_from) and not row.get("bin_from"):
            errors.append(f"Не заповнено колонку „Комірка-відправник“ у рядку {no} списку „Запаси“")
        if kind != "to_department" and _uses_bins(doc.warehouse_to) and not row.get("bin_to"):
            errors.append(f"Не заповнено колонку „Комірка-отримувач“ у рядку {no} списку „Запаси“")
        if (
            kind != "to_department"
            and doc.warehouse_to == doc.warehouse_from
            and row.get("bin_from") == row.get("bin_to")
        ):
            errors.append(f"Комірки відправника і отримувача збігаються (рядок {no})")


def _balance(table, where, values):
    result = frappe.db.sql(f"select coalesce(sum(qty), 0) from `{table}` where {where}", values)  # noqa: S608
    return float(result[0][0]) if result else 0.0


def _bin_balance(warehouse, bin_, item, variant, batch):
    result = frappe.db.sql(
        "select coalesce(sum(case when direction = 'receipt' then qty else -qty end), 0) from `tabStock In Warehouses` "
        "where warehouse = %s and bin = %s and item = %s and coalesce(item_variant, '') = %s and coalesce(batch, '') = %s",
        (warehouse, bin_, item, variant or "", batch or ""),
    )
    return float(result[0][0]) if result else 0.0


def _free_balance(doc, item, variant, batch):
    return _balance(
        "tabStock",
        "organization = %s and warehouse = %s and item = %s and coalesce(item_variant, '') = %s and coalesce(batch, '') = %s "
        "and coalesce(customer_order, '') = '' and coalesce(production_order, '') = ''",
        (doc.organization, doc.warehouse_from, item, variant or "", batch or ""),
    )


def _check_balances(doc, rows, errors):
    """The free balance of the sending warehouse and the balance of the bin cover what the document takes (base units)."""
    from hivefirm.inventory.balances import _allow_negative

    if _allow_negative():
        return
    by_position: dict = {}
    by_bin: dict = {}
    for row in rows:
        if not row.get("item") or not (row.get("qty") or 0) > 0:
            continue
        qty = float(row.qty) * _factor(row)
        position = (row.item, row.get("item_variant") or "", row.get("batch") or "")
        by_position[position] = by_position.get(position, 0.0) + qty
        if row.get("bin_from"):
            key = (row.bin_from, *position)
            by_bin[key] = by_bin.get(key, 0.0) + qty
    warehouse = _title("Business Unit", doc.warehouse_from)
    for (item, variant, batch), need in by_position.items():
        have = _free_balance(doc, item, variant, batch)
        if need > have + 1e-9:
            name = frappe.db.get_value("Item", item, "item_name") or item
            errors.append(f"Недостатньо залишку „{name}“ на складі „{warehouse}“: потрібно {_number(need)}, вільно {_number(max(have, 0))}")
    for (bin_, item, variant, batch), need in by_bin.items():
        have = _bin_balance(doc.warehouse_from, bin_, item, variant, batch)
        if need > have + 1e-9:
            name = frappe.db.get_value("Item", item, "item_name") or item
            errors.append(f"Недостатньо залишку „{name}“ у комірці „{_title('Storage Bin', bin_)}“: потрібно {_number(need)}, є {_number(max(have, 0))}")


def _check_serials(doc, rows, errors):
    from hivefirm.inventory.doctype.stock_transfer.stock_transfer_form import _serial_in_place

    count: dict = {}
    for serial in doc.get(SERIALS) or []:
        number = serial.get("inventory_row")
        row = next((r for r in rows if r.idx == number), None)
        if row is None or not serial.get("serial_number"):
            continue
        count[number] = count.get(number, 0) + 1
        if not _serial_in_place(doc, serial.serial_number, row.get("bin_from")):
            code = frappe.db.get_value("Serial Number", serial.serial_number, "serial_number") or serial.serial_number
            errors.append(f"Серійний номер „{code}“ відсутній на складі „{_title('Business Unit', doc.warehouse_from)}“")
    for no, row in enumerate(rows, 1):
        if row.get("item") and frappe.db.get_value("Item", row.item, "use_serial_numbers"):
            expected = float(row.get("qty") or 0) * _factor(row)
            if abs(count.get(row.idx, 0) - expected) > 1e-9:
                errors.append(f"Кількість серійних номерів у рядку {no} ({count.get(row.idx, 0)}) має збігатися з кількістю ({_number(expected)})")


def check_post(doc):
    """Posting: a non-empty list, item and `qty` > 0, bins, retail price, balances, serial numbers, open period."""
    rows = _rows(doc)
    errors = []
    if not rows:
        errors.append("Не заповнено список „Запаси“")
    else:
        _check_rows(doc, rows, errors)
        _check_bins(doc, rows, errors)
        if not errors:
            _check_balances(doc, rows, errors)
            _check_serials(doc, rows, errors)
    check_period(doc, errors)
    _throw(errors)


# ---------------------------------------------------------------- create on the basis of a Customer Order (SKL-050)


def _uom_factor(row):
    """Factor of the unit of the Customer Order row to the base unit."""
    return float(row.get("conversion_factor") or 1) or 1.0


@frappe.whitelist()
def make_from_customer_order(source_name):
    """Stock Transfer to the reserve warehouse of a posted Customer Order: the part of the rows not yet reserved."""
    from hivefirm.inventory.doctype.stock_transfer.stock_transfer_form import _main_warehouse

    order = frappe.get_doc("Customer Order", source_name)
    if order.docstatus != 1:
        frappe.throw(f"Замовлення „{order.name}“ не проведене")

    doc = frappe.new_doc("Stock Transfer")
    doc.organization = order.organization
    doc.operation_kind = "between_warehouses"
    doc.warehouse_to = order.get("reserve_warehouse")
    warehouse_from = _main_warehouse()
    doc.warehouse_from = warehouse_from if warehouse_from and warehouse_from != doc.warehouse_to else None
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    for row in order.get("inventory") or []:
        if not row.get("item") or frappe.db.get_value("Item", row.item, "item_type") not in STOCK_ITEM_TYPES:
            continue
        # the order row is in its own unit: the quantity stays in it, the factor is the row's
        qty = round(float(row.get("qty") or 0) - float(row.get("reserve") or 0), 3)
        if qty <= 0:
            continue
        doc.append(
            TABLE,
            {
                "item": row.item,
                "item_variant": row.get("item_variant"),
                "uom_doctype": row.get("uom_doctype"),
                "uom": row.get("uom"),
                "conversion_factor": _uom_factor(row),
                "qty": qty,
            },
        )
    return doc


# ---------------------------------------------------------------- shipping and receipt statuses (SKL-050)


def _order_warehouse(warehouse):
    return bool(warehouse) and bool(frappe.db.get_value("Business Unit", warehouse, "use_order_scheme"))


def _register_rest(register, warehouse, doc):
    """Rest of the register on the document: receipts minus expenses."""
    result = frappe.db.sql(
        f"select coalesce(sum(case when direction = 'receipt' then qty else -qty end), 0) from `tab{register}` "  # noqa: S608
        "where warehouse = %s and basis_document_type = 'Stock Transfer' and basis_document = %s",
        (warehouse, doc.name),
    )
    return float(result[0][0]) if result else 0.0


def transfer_shipping_status(doc):
    """«Не відвантажено» / «Відвантажено» for a posted transfer from an order warehouse; otherwise None."""
    if doc.get("docstatus") != 1 or not _order_warehouse(doc.get("warehouse_from")):
        return None
    return "Не відвантажено" if _register_rest("Stock To Ship", doc.warehouse_from, doc) > 1e-9 else "Відвантажено"


def transfer_receipt_status(doc):
    """«Не отримано» / «Отримано» for a posted transfer to an order warehouse; otherwise None."""
    if doc.get("docstatus") != 1 or doc.get("operation_kind") == "to_department" or not _order_warehouse(doc.get("warehouse_to")):
        return None
    return "Не отримано" if _register_rest("Stock To Receive", doc.warehouse_to, doc) > 1e-9 else "Отримано"
