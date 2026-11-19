# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Opening Balance Entry: the «Серійні номери запасів» table — commands and helpers (KOM-197).

Source: docs/компанія/введення-початкових-залишків.md (Табличні частини › Серійні номери запасів;
Поведінка полів › ТЧ «Серійні номери запасів»).
"""

import frappe
from frappe.utils import cint

from hivefirm.company.doctype.opening_balance_entry.opening_balance_pick import renumber

TABLE = "inventory_serials"
STOCK_TABLE = "inventory"
MAX_RANGE = 1000


def _get(row, key, default=None):
    return row.get(key, default) if isinstance(row, dict) else getattr(row, key, default)


def _set(row, key, value):
    if isinstance(row, dict):
        row[key] = value
    else:
        setattr(row, key, value)


def inventory_row(doc, number):
    """The row of «Запаси» with the number `number` (1-based), or None."""
    rows = _get(doc, STOCK_TABLE, None) or []
    number = cint(number)
    return rows[number - 1] if 1 <= number <= len(rows) else None


def serial_balance(serial_number):
    """Balance of the number on any warehouse by the register «Серійні номери в запасах»."""
    result = frappe.db.sql(
        "select coalesce(sum(case when direction = 'receipt' then qty else -qty end), 0) "
        "from `tabSerial Numbers Stock` where serial_number = %(serial_number)s",
        {"serial_number": serial_number},
    )
    return float(result[0][0]) if result else 0.0


def serial_belongs(serial_number, row):
    """The number belongs to the item and the variant of the row of «Запаси»."""
    found = frappe.db.get_value("Serial Number", serial_number, ["item", "item_variant"], as_dict=True)
    if not found:
        return False
    return found.item == _get(row, "item") and (found.item_variant or None) == (_get(row, "item_variant") or None)


def _append(doc, values):
    if hasattr(doc, "append"):
        return doc.append(TABLE, values)
    row = dict(values)
    doc.setdefault(TABLE, []).append(row)
    return row


def add_serials_for_row(doc, inventory_idx):
    """Command «Ввести серійні номери» in a row of «Запаси»: a new row of the table for that row (its bin)."""
    stock = inventory_row(doc, inventory_idx)
    row = _append(
        doc,
        {
            "inventory_idx": cint(inventory_idx),
            "bin": (_get(stock, "bin") or None) if stock is not None else None,
        },
    )
    renumber(doc, TABLE)
    return row


def create_serial_range(doc, inventory_idx, prefix, from_number, to_number):
    """Command «Створити серійні номери»: `<prefix><n>` for n in from_number…to_number, one table row each."""
    stock = inventory_row(doc, inventory_idx)
    if stock is None:
        frappe.throw(f"Рядок запасів {cint(inventory_idx)} не знайдено")
    start, end = cint(from_number), cint(to_number)
    if end < start:
        frappe.throw("Кінцеве число діапазону не може бути меншим за початкове")
    if end - start + 1 > MAX_RANGE:
        frappe.throw(f"Діапазон серійних номерів не може перевищувати {MAX_RANGE}")
    item, variant, bin_ = _get(stock, "item"), _get(stock, "item_variant") or None, _get(stock, "bin") or None
    added = []
    for number in range(start, end + 1):
        code = f"{prefix or ''}{number}"
        found = frappe.db.get_value(
            "Serial Number",
            {"item": item, "item_variant": variant if variant else ["is", "not set"], "serial_number": code},
        )
        if found:
            name = found
        else:
            created = frappe.get_doc(
                {"doctype": "Serial Number", "item": item, "item_variant": variant, "serial_number": code}
            ).insert()
            name = created.name
        added.append(_append(doc, {"inventory_idx": cint(inventory_idx), "serial_number": name, "bin": bin_}))
    renumber(doc, TABLE)
    return added
