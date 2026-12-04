# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Shipment: save checks of the «Серійні номери» table (PRD-064).

Source of truth: docs/продажі/видаткова-накладна.md (section «Поведінка полів › ТЧ «Серійні номери»»).
The count of numbers per row and the register balance at posting are checked by PRD-066.
"""

import frappe
from frappe import _

from beeone_app.sales.doctype.sales_shipment.sales_shipment_registry import save_check
from beeone_app.sales.doctype.sales_shipment.sales_shipment_serials_form import SERIALS, serial_balance


@save_check
def check_serial_numbers(doc):
    inventory = {row.idx: row for row in (doc.get("inventory") or [])}
    seen = set()
    for row in doc.get(SERIALS) or []:
        target = inventory.get(row.inventory_row)
        if target is None:
            frappe.throw(_("Серійний номер без рядка запасів"))
        if not row.serial_number:
            continue
        code = frappe.db.get_value("Serial Number", row.serial_number, "serial_number") or row.serial_number
        if row.serial_number in seen:
            frappe.throw(_("Серійний номер „{0}“ повторюється в документі").format(code))
        seen.add(row.serial_number)
        if serial_balance(row.serial_number, doc.get("warehouse"), target.get("bin") or None, doc.get("organization")) <= 0:
            warehouse = frappe.db.get_value("Business Unit", doc.get("warehouse"), "title") or doc.get("warehouse")
            frappe.throw(_("Серійний номер „{0}“ відсутній на складі „{1}“").format(code, warehouse))
