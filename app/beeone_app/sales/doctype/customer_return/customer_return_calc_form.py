# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Return: «При зміні», choices, visibility and save checks of the calculating columns of the «Запаси» table —
quantity, unit, price, amount, VAT — and of the «Серійні номери» table (PRD-113).

Source of truth: docs/продажі/повернення-від-покупця.md (algorithm А2, section «Поведінка полів» › «Запаси», «Серійні номери»).
The arithmetic is A2 of `customer_order/pricing.py` (PRD-023) without discounts: the price of a return is already after
the discount. The totals are counted by `calc_customer_return_totals` (PRD-111); the identity columns and the fill by
the base shipment are PRD-112; the checks of posting (`qty` > 0, count of serial numbers) are PRD-114.
"""

import frappe
from frappe import _

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, totals
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_return.customer_return_header2_form import (
    _exempt_vat_rate,
    calc_customer_return_totals,
)
from beeone_app.sales.doctype.customer_return.customer_return_registry import save_check

DOCTYPE = "Customer Return"
TABLE = "inventory"
SERIALS = "serial_numbers"
BASE_DOCTYPE = "Sales Shipment"
COMMISSION = "from_commission_agent"
QTY_PRECISION = 3
TOLERANCE = pricing.Decimal("0.01")
AMOUNT_FIELDS = ("price", "amount", "vat_amount", "total")


def _setting(fieldname):
    """A constant of BeeOne Settings; None when the setting does not exist."""
    from beeone_app.company.settings import get_setting

    try:
        return get_setting(fieldname)
    except Exception:
        return None


def _rows(doc):
    return list(pricing._get(doc, TABLE, []) or [])


def _serial_rows(doc):
    return list(pricing._get(doc, SERIALS, []) or [])


def _is_commission(doc):
    return pricing._get(doc, "operation_kind") == COMMISSION


def _row_no(row, fallback=0):
    return pricing._get(row, "idx") or fallback


def _item_name(item):
    return frappe.db.get_value("Item", item, "item_name") or item


def _factor(row):
    return pricing._dec(pricing._get(row, "conversion_factor", 1)) or pricing.Decimal(1)


def _base_row(doc, row):
    """The row of the base shipment the row was filled from; None without a base or a row number."""
    base = pricing._get(doc, "base_shipment")
    number = pricing._get(row, "shipment_row")
    if not base or not number or not frappe.db.exists(BASE_DOCTYPE, base):
        return None
    rows = list(frappe.get_doc(BASE_DOCTYPE, base).get(TABLE) or [])
    return rows[int(number) - 1] if 0 < int(number) <= len(rows) else None


def _base_unit_price(base_row):
    """The price of the base row per base unit of the item (already after the discount)."""
    qty = pricing._dec(base_row.get("qty"))
    if not qty:
        return pricing._dec(base_row.get("price")) / _factor(base_row)
    return pricing._dec(base_row.get("amount")) / qty / _factor(base_row)


def _snap(row, factor):
    pricing._set(row, "conversion_factor", float(factor))


def _clear_amounts(row):
    """A commission row has no sums; its rate stays: «Ставка ПДВ» is a required column (docs «Ставка ПДВ … обов'язкові:
    так»), so a cleared rate made a return from a commission agent impossible to save."""
    for fieldname in AMOUNT_FIELDS:
        pricing._set(row, fieldname, 0)
    if not pricing._get(row, "vat_rate") and pricing._get(row, "item"):
        pricing._set(row, "vat_rate", frappe.db.get_value("Item", pricing._get(row, "item"), "vat_rate"))


def _recalc(doc, row):
    """A2 of the row without discounts; a return from a commission agent has no prices and sums."""
    if _is_commission(doc):
        _clear_amounts(row)
        return
    pricing._set(row, "discount_percent", 0)
    pricing.recalc_row(doc, row)


# ---------------------------------------------------------------- qty, uom


@on_change(DOCTYPE, "inventory.qty")
def on_change_qty(doc, row=None):
    if row is None:
        return
    pricing._set(row, "qty", float(round(pricing._dec(pricing._get(row, "qty")), QTY_PRECISION)))
    _recalc(doc, row)


@on_change(DOCTYPE, "inventory.uom")
def on_change_uom(doc, row=None):
    """The factor is taken from the catalogue and the price follows it proportionally; then A2."""
    if row is None:
        return
    old_factor = _factor(row)
    factor = pricing.Decimal(1)
    if pricing._get(row, "uom_doctype") == "Item UOM" and pricing._get(row, "uom"):
        factor = pricing._dec(frappe.db.get_value("Item UOM", pricing._get(row, "uom"), "conversion_factor")) or factor
    _snap(row, factor)
    if not _is_commission(doc):
        price = pricing._dec(pricing._get(row, "price")) * factor / old_factor
        pricing._set(row, "price", float(pricing._round2(price)))
    _recalc(doc, row)


@choice(DOCTYPE, "inventory.uom")
def uom_choice(doc, row=None):
    return pricing.uom_filters(row)


# ---------------------------------------------------------------- price, amount


@on_change(DOCTYPE, "inventory.price")
def on_change_price(doc, row=None):
    if row is None or _is_commission(doc):
        return
    _recalc(doc, row)


@on_change(DOCTYPE, "inventory.amount")
def on_change_amount(doc, row=None):
    """A manual amount gives the price (`qty` = 0 leaves the price); VAT follows."""
    if row is None or _is_commission(doc):
        return
    pricing.recalc_from_amount(row, doc)


# ---------------------------------------------------------------- VAT


@on_change(DOCTYPE, "inventory.vat_rate")
def on_change_vat_rate(doc, row=None):
    if row is None or _is_commission(doc):
        return
    if pricing._get(doc, "vat_taxation") == "not_taxable" and pricing._get(row, "vat_rate") != _exempt_vat_rate():
        pricing._set(row, "vat_rate", _exempt_vat_rate())
    _recalc(doc, row)


@on_change(DOCTYPE, "inventory.vat_amount")
def on_change_vat_amount(doc, row=None):
    if row is not None and not _is_commission(doc):
        pricing.recalc_from_vat_amount(row, doc)


@choice(DOCTYPE, "inventory.vat_rate")
def vat_rate_choice(doc, row=None):
    if pricing._get(doc, "vat_taxation") == "not_taxable":
        return {"vat_kind": "exempt"}
    return {}


# ---------------------------------------------------------------- visibility


def calc_field_state(doc, field):
    """Availability of a calculating column of «Запаси»: {"read_only": bool, "hidden": bool}."""
    read_only = hidden = False
    commission = _is_commission(doc)
    not_taxable = pricing._get(doc, "vat_taxation") == "not_taxable"
    if field == "uom":
        hidden = not _setting("use_multiple_uom")
    elif field in ("price", "amount"):
        hidden = commission
    elif field in ("vat_rate", "vat_amount", "total"):
        hidden = commission or not_taxable
    return {"read_only": read_only, "hidden": hidden}


def row_calc_state(doc, row, field):
    """The same for one row: the price of a row with a base shipment is read-only."""
    state = calc_field_state(doc, field)
    if field == "price" and pricing._get(row, "shipment_row"):
        state["read_only"] = True
    return state


def serial_table_hidden(doc):
    """The «Серійні номери» column is shown at `use_serial_numbers`."""
    return not _setting("use_serial_numbers")


def serial_row_hidden(doc, row):
    """...and only for an item with serial records."""
    inventory = _inventory_row(doc, pricing._get(row, "inventory_row"))
    item = pricing._get(inventory, "item") if inventory is not None else None
    return serial_table_hidden(doc) or not (item and frappe.db.get_value("Item", item, "use_serial_numbers"))


# ---------------------------------------------------------------- totals


def _snap_amount(row):
    """An amount that differs from `qty × price` by the tolerance only is corrected before the totals."""
    calculated = pricing._amount_without_discount(row)
    if abs(pricing._dec(pricing._get(row, "amount")) - calculated) <= TOLERANCE:
        pricing._set(row, "amount", float(calculated))


@totals(DOCTYPE)
def recalc_rows_before_totals(doc):
    """The server recounts VAT and «Всього» of every row; a commission row has no sums."""
    for row in _rows(doc):
        if _is_commission(doc):
            _clear_amounts(row)
            continue
        _snap_amount(row)
        pricing._count_vat(doc, row)
    calc_customer_return_totals(doc)


# ---------------------------------------------------------------- server checks of «Запаси»


def _check_uom(row, no):
    """The unit belongs to the item; the factor of an Item UOM is rewritten from the catalogue."""
    if pricing._get(row, "uom_doctype") != "Item UOM":
        return
    values = frappe.db.get_value(
        "Item UOM", pricing._get(row, "uom"), ["item", "uom", "conversion_factor"], as_dict=True
    )
    if not values:
        return
    if values.item != pricing._get(row, "item"):
        uom_name = frappe.db.get_value("UOM", values.uom, "uom_name") or values.uom
        frappe.throw(
            _("Одиниця „{0}“ не належить номенклатурі „{1}“ (рядок {2})").format(
                uom_name, _item_name(pricing._get(row, "item")), no
            ),
            frappe.ValidationError,
        )
    _snap(row, values.conversion_factor or 1)


def _check_qty(row, no):
    if pricing._dec(pricing._get(row, "qty")) < 0:
        frappe.throw(_("Кількість у рядку {0} не може бути від'ємною").format(no), frappe.ValidationError)


def _check_price(doc, row, no):
    price = pricing._dec(pricing._get(row, "price"))
    if price < 0:
        frappe.throw(_("Ціна в рядку {0} не може бути від'ємною").format(no), frappe.ValidationError)
    calculated = pricing._amount_without_discount(row)
    if abs(pricing._dec(pricing._get(row, "amount")) - calculated) > TOLERANCE:
        frappe.throw(_("Сума в рядку {0} не відповідає ціні й кількості").format(no), frappe.ValidationError)
    pricing._set(row, "amount", float(calculated))
    base_row = _base_row(doc, row)
    if base_row is None:
        return
    limit = pricing._round2(_base_unit_price(base_row) * _factor(row))
    if price - limit > TOLERANCE:
        frappe.throw(_("Ціна в рядку {0} перевищує ціну продажу").format(no), frappe.ValidationError)
    if abs(price - limit) > TOLERANCE:
        frappe.throw(_("Ціну в рядку {0} взято з підстави і змінити її не можна").format(no), frappe.ValidationError)


def _check_vat(doc, row, no):
    rate = pricing._get(row, "vat_rate")
    if pricing._get(doc, "vat_taxation") == "not_taxable":
        if not rate or frappe.db.get_value("VAT Rate", rate, "vat_kind") != "exempt":
            frappe.throw(
                _("У рядку {0} для документа без ПДВ допускається лише ставка „Без ПДВ“").format(no),
                frappe.ValidationError,
            )
    base_row = _base_row(doc, row)
    if base_row is not None and base_row.get("vat_rate") != rate:
        frappe.throw(_("Ставка ПДВ у рядку {0} має збігатися зі ставкою підстави").format(no), frappe.ValidationError)
    pricing._count_vat(doc, row)  # VAT and «Всього» are recounted by the server


@save_check
def check_calc_lines(doc):
    commission = _is_commission(doc)
    for position, row in enumerate(_rows(doc), start=1):
        if not pricing._get(row, "item"):
            continue
        no = _row_no(row, position)
        if pricing._get(row, "uom"):
            _check_uom(row, no)
        _check_qty(row, no)
        if commission:
            _clear_amounts(row)
            continue
        _check_price(doc, row, no)
        _check_vat(doc, row, no)
    calc_customer_return_totals(doc)  # the rows were corrected after @totals


# ---------------------------------------------------------------- «Серійні номери»


def _inventory_row(doc, number):
    rows = _rows(doc)
    if number and 0 < int(number) <= len(rows):
        return rows[int(number) - 1]
    return None


def _shipped_balance(doc, serial_number):
    """Balance of the state «Відвантажено» of a number; the rows written by this document are not counted."""
    conditions = ["`serial_number` = %(number)s", "`state` = 'shipped'"]
    values = {"number": serial_number}
    if pricing._get(doc, "name"):
        conditions.append("(`registrar` IS NULL OR `registrar` != %(own)s OR `registrar_type` != %(own_type)s)")
        values.update(own=pricing._get(doc, "name"), own_type=DOCTYPE)
    found = frappe.db.sql(
        f"select coalesce(sum(`qty`), 0) from `tabSerial Numbers Stock` where {' and '.join(conditions)}", values
    )
    return pricing._dec(found[0][0]) if found else pricing.Decimal(0)


def shipped_to_counterparty(doc, serial_number):
    """True when the number is «Відвантажено» and was shipped to the counterparty of the document."""
    counterparty = pricing._get(doc, "counterparty")
    if not counterparty or _shipped_balance(doc, serial_number) <= 0:
        return False
    found = frappe.db.sql(
        "select 1 from `tabSerial Numbers Stock` s join `tabSales Shipment` d on d.name = s.registrar "
        "where s.serial_number = %s and s.state = 'shipped' and s.direction = 'receipt' "
        "and s.registrar_type = %s and d.counterparty = %s limit 1",
        (serial_number, BASE_DOCTYPE, counterparty),
    )
    return bool(found)


@choice(DOCTYPE, "serial_numbers.inventory_row")
def inventory_row_choice(doc, row=None):
    """Only the rows of «Запаси» whose item keeps serial records (numbers of rows, not links)."""
    numbers = [
        pricing._get(r, "idx")
        for r in _rows(doc)
        if pricing._get(r, "item") and frappe.db.get_value("Item", pricing._get(r, "item"), "use_serial_numbers")
    ]
    return {"idx": ["in", numbers or [0]]}


@choice(DOCTYPE, "serial_numbers.serial_number")
def serial_number_choice(doc, row=None):
    """Owner = the item of the row, state «Відвантажено» to the counterparty of the document."""
    inventory = _inventory_row(doc, pricing._get(row, "inventory_row")) if row is not None else None
    if inventory is None or not pricing._get(doc, "counterparty"):
        return {"disabled": 0, "name": ["in", [""]]}
    filters = {"item": pricing._get(inventory, "item"), "disabled": 0}
    taken = {pricing._get(r, "serial_number") for r in _serial_rows(doc) if r is not row}
    names = [
        name
        for name in frappe.get_all("Serial Number", filters=filters, pluck="name")
        if name not in taken and shipped_to_counterparty(doc, name)
    ]
    filters["name"] = ["in", names or [""]]
    return filters


@save_check
def check_serial_numbers(doc):
    inventory = _rows(doc)
    for row in _serial_rows(doc):
        number = pricing._get(row, "inventory_row")
        if not number or not 0 < int(number) <= len(inventory):
            frappe.throw(_("Серійний номер без рядка запасів"), frappe.ValidationError)
        serial_number = pricing._get(row, "serial_number")
        if not serial_number:
            continue
        code = frappe.db.get_value("Serial Number", serial_number, "serial_number") or serial_number
        item = pricing._get(inventory[int(number) - 1], "item")
        if frappe.db.get_value("Serial Number", serial_number, "item") != item or not shipped_to_counterparty(
            doc, serial_number
        ):
            counterparty = pricing._get(doc, "counterparty")
            title = frappe.db.get_value("Counterparty", counterparty, "counterparty_name") if counterparty else None
            frappe.throw(
                _("Серійний номер „{0}“ не відвантажено контрагенту „{1}“").format(code, title or counterparty or ""),
                frappe.ValidationError,
            )
