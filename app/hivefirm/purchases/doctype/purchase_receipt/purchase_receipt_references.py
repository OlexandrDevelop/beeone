# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Purchase Receipt: the batches and the serial numbers created on posting (ZAK-027).

Source of truth: docs/закупівлі/прибуткова-накладна.md (колонка «Партія», ТЧ «Серійні номери», «Відкриті питання»): a row with
an empty batch of an item accounted by batches gets a new batch on posting (the date is `supplier_date`, the document is
this one) when the cost method is FIFO; the records of the catalog «Серійні номери» are created by the rows of the table
«Серійні номери».
"""

import frappe
from frappe.utils import getdate, nowdate

SERIALS = "serial_numbers"


def _uses_batches(item) -> bool:
    return bool(frappe.db.get_value("Item", item, "use_batches"))


def _uses_fifo(doc, item) -> bool:
    """The write-off method of the item; an empty one is taken from the accounting policy of the organization."""
    method = frappe.db.get_value("Item", item, "write_off_method")
    if method:
        return method == "fifo"
    if not doc.get("organization"):
        return False
    cost_method = frappe.db.get_value(
        "Accounting Policy",
        {"organization": doc.get("organization"), "valid_from": ["<=", str(doc.get("posting_date") or nowdate())[:10]]},
        "cost_method",
        order_by="valid_from desc",
    )
    return cost_method == "fifo"


def create_batches(doc):
    """A new batch per row with an empty batch (FIFO); the id is written back to the row before the movements."""
    date = str(doc.get("supplier_date") or doc.get("posting_date") or nowdate())[:10]
    for row in doc.get("inventory") or []:
        item = row.get("item")
        if not item or row.get("batch") or not _uses_batches(item) or not _uses_fifo(doc, item):
            continue
        batch = frappe.new_doc("Item Batch")
        batch.item = item
        batch.batch_no = f"Партія {doc.name}/{row.get('idx')} від {getdate(date).strftime('%d.%m.%Y')}"
        # the date of the batch is the date of the supplier document; the catalog forbids a date in the future
        if getdate(date) <= getdate(nowdate()):
            batch.manufacturing_date = date
        batch.insert(ignore_permissions=True)
        row.batch = batch.name


def serial_name(item, variant, text):
    filters = {"item": item, "serial_number": text, "item_variant": variant if variant else ["is", "not set"]}
    return frappe.db.get_value("Serial Number", filters, "name")


def serial_rows(doc):
    """[(inventory row, text, serial row)] of the table: the row of «Запаси» is found by its number (`inventory_row`)."""
    by_number = {int(row.get("idx") or no): row for no, row in enumerate(doc.get("inventory") or [], 1)}
    result = []
    for serial in doc.get(SERIALS) or []:
        text = str(serial.get("serial_text") or "").strip()
        row = by_number.get(int(serial.get("inventory_row") or 0))
        if text and row is not None:
            result.append((row, text, serial))
    return result


def create_serials(doc):
    """Records of the catalog for the typed numbers (the item, the variant and the batch of the row); existing ones are reused."""
    for row, text, serial in serial_rows(doc):
        item, variant = row.get("item"), row.get("item_variant") or None
        name = serial_name(item, variant, text)
        if name:
            if serial.get("warranty_until"):
                frappe.db.set_value("Serial Number", name, "warranty_until", serial.warranty_until, update_modified=False)
            continue
        record = frappe.new_doc("Serial Number")
        record.item = item
        record.item_variant = variant
        record.batch = row.get("batch") or None
        record.serial_number = text
        record.warranty_until = serial.get("warranty_until") or None
        record.insert(ignore_permissions=True)


def create_references(doc):
    create_batches(doc)
    create_serials(doc)
