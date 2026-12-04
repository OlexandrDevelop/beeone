# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Shift: create on the basis — Retail Sales Report Doc and POS Cash Movement (ROZ-059).

Source of truth: docs/роздріб/зміна.md (section «Введення на підставі»). The methods return an unsaved target
document; the shift is not changed. Creating the report on closing is ROZ-155 (not here).
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import flt, get_datetime

SHIFT = "POS Shift"
REPORT = "Retail Sales Report Doc"
CASH_MOVEMENT = "POS Cash Movement"

PURPOSE = "Інкасація виручки"

MESSAGE_REPORT_NOT_CLOSED = "Звіт про роздрібні продажі створюється для закритої зміни"
MESSAGE_REPORT_EXISTS = "Для зміни вже створено звіт про роздрібні продажі"
MESSAGE_MOVEMENT_NOT_OPEN = "Службова видача створюється для відкритої зміни"


def _shift(source_name):
    return frappe.get_doc(SHIFT, source_name)


def _cash_amount(shift) -> float:
    """Amount of the cash-out: |cash_difference| when it is not zero, else the expected cash of the shift."""
    difference = Decimal(str(shift.get("cash_difference") or 0))
    amount = abs(difference) if difference else Decimal(str(shift.get("expected_cash") or 0))
    return float(amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _z_difference(shift) -> float:
    from beeone_app.retail.shift_service import _z_difference

    return round(sum(_z_difference(shift).values()), 2)


@frappe.whitelist()
def make_retail_report_from_shift(source_name):
    """Retail Sales Report Doc of a closed shift that has no report yet."""
    shift = _shift(source_name)
    if shift.shift_state != "closed":
        frappe.throw(MESSAGE_REPORT_NOT_CLOSED)
    if shift.get("retail_report") or frappe.db.exists(REPORT, {"shift": shift.name, "docstatus": ["<", 2]}):
        frappe.throw(MESSAGE_REPORT_EXISTS)

    register = frappe.db.get_value(
        "POS Register", shift.pos_register, ["organization", "store", "warehouse"], as_dict=True
    ) or frappe._dict()
    doc = frappe.new_doc(REPORT)
    doc.operation_kind = "automated"
    doc.pos_register = shift.pos_register
    doc.shift = shift.name
    doc.organization = shift.get("organization") or register.organization
    doc.store = shift.get("store") or register.store
    doc.warehouse = register.warehouse
    doc.period_from = get_datetime(f"{shift.posting_date} {shift.get('posting_time') or '00:00:00'}").date()
    doc.period_to = get_datetime(shift.closed_at).date() if shift.get("closed_at") else shift.posting_date
    doc.sales_cash = flt(shift.get("sell_cash"))
    doc.sales_card = flt(shift.get("sell_card"))
    doc.returns_total = flt(shift.get("return_cash")) + flt(shift.get("return_card"))
    doc.z_difference = _z_difference(shift)
    doc.cash_difference = flt(shift.get("cash_difference"))
    return doc


@frappe.whitelist()
def make_cash_movement_from_shift(source_name):
    """POS Cash Movement «Видача» (collection of the takings) of an open shift."""
    shift = _shift(source_name)
    if shift.shift_state != "open":
        frappe.throw(MESSAGE_MOVEMENT_NOT_OPEN)

    register = frappe.db.get_value(
        "POS Register", shift.pos_register, ["organization", "cash_box", "currency"], as_dict=True
    ) or frappe._dict()
    doc = frappe.new_doc(CASH_MOVEMENT)
    doc.operation_kind = "service_out"
    doc.pos_register = shift.pos_register
    doc.shift = shift.name
    doc.organization = shift.get("organization") or register.organization
    doc.cashier = shift.get("cashier")
    doc.currency = register.currency
    doc.cash_box = register.cash_box
    doc.counterparty_kind = "cash_box"
    doc.amount = _cash_amount(shift)
    doc.purpose = PURPOSE
    return doc
