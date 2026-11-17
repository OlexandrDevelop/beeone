# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Shipment: «При створенні/копіюванні», choices and row links of the «Серійні номери» table (PRD-064).

Source of truth: docs/продажі/видаткова-накладна.md (sections «Табличні частини › Серійні номери», «Поведінка полів › ТЧ «Серійні номери»»).
The save checks are in `sales_shipment_serials_checks.py`; the count of numbers per row is checked at posting (PRD-066).
"""

import frappe

from hivefirm.core.choice import choice
from hivefirm.core.forms import on_copy, on_create, totals
from hivefirm.sales.doctype.customer_order import pricing

DOCTYPE = "Sales Shipment"
SERIALS = "serial_numbers"


def _serial_rows(doc):
    return list(pricing._get(doc, SERIALS, []))


def serial_balance(serial_number, warehouse, bin_=None, organization=None):
    """1 when the number is on the warehouse (and in the bin), 0 otherwise: register «Серійні номери в запасах»."""
    filters = {"serial_number": serial_number, "warehouse": warehouse, "bin": bin_, "organization": organization}
    conditions, values = ["1 = 1"], {}
    for key, value in filters.items():
        if value is None:
            continue
        conditions.append(f"`{key}` = %({key})s")
        values[key] = value
    result = frappe.db.sql(
        "select coalesce(sum(case when direction = 'receipt' then qty else -qty end), 0) "
        f"from `tabSerial Numbers Stock` where {' and '.join(conditions)}",
        values,
    )
    return float(result[0][0]) if result else 0.0


def _inventory_row(doc, number):
    rows = list(pricing._get(doc, pricing.TABLE, []))
    for row in rows:
        if pricing._get(row, "idx") == number:
            return row
    return None


@on_create(DOCTYPE)
def on_create_serials(doc):
    doc.set(SERIALS, []) if hasattr(doc, "set") else doc.update({SERIALS: []})


@on_copy(DOCTYPE)
def on_copy_serials(doc, source):
    """Serial numbers are not copied."""
    doc.set(SERIALS, []) if hasattr(doc, "set") else doc.update({SERIALS: []})


@choice(DOCTYPE, "serial_numbers.inventory_row")
def inventory_row_choice(doc, row=None):
    """Only the rows of «Запаси» whose item keeps serial records (numbers of rows, not links)."""
    numbers = [
        pricing._get(r, "idx")
        for r in pricing._get(doc, pricing.TABLE, [])
        if pricing._get(r, "item") and frappe.db.get_value("Item", pricing._get(r, "item"), "use_serial_numbers")
    ]
    return {"idx": ["in", numbers or [0]]}


@choice(DOCTYPE, "serial_numbers.serial_number")
def serial_number_choice(doc, row=None):
    inventory = _inventory_row(doc, pricing._get(row, "inventory_row")) if row is not None else None
    if inventory is None:
        return {"disabled": 0, "name": ["in", [""]]}
    warehouse = pricing._get(doc, "warehouse")
    bin_ = pricing._get(inventory, "bin") or None
    filters = {"item": pricing._get(inventory, "item"), "disabled": 0}
    variant = pricing._get(inventory, "item_variant")
    filters["item_variant"] = variant if variant else ["is", "not set"]
    taken = {pricing._get(r, "serial_number") for r in _serial_rows(doc) if r is not row}
    names = [
        name
        for name in frappe.get_all("Serial Number", filters=filters, pluck="name")
        if name not in taken
        and serial_balance(name, warehouse, bin_, pricing._get(doc, "organization")) > 0
    ]
    filters["name"] = ["in", names or [""]]
    return filters


@totals(DOCTYPE)
def follow_inventory_renumbering(doc):
    """A deleted or moved row of «Запаси» shifts `inventory_row` of its serial numbers (the row is found by name)."""
    before = doc.get_doc_before_save() if hasattr(doc, "get_doc_before_save") else None
    if before is None:
        return
    old_numbers = {
        pricing._get(r, "name"): pricing._get(r, "idx") for r in pricing._get(before, pricing.TABLE, []) if pricing._get(r, "name")
    }
    new_numbers = {old_numbers[n]: pricing._get(r, "idx") for r in pricing._get(doc, pricing.TABLE, []) if (n := pricing._get(r, "name")) in old_numbers}
    for row in _serial_rows(doc):
        old = pricing._get(row, "inventory_row")
        if old in new_numbers:
            pricing._set(row, "inventory_row", new_numbers[old])
