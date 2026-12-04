# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Service Act: the lock of the amounts after a tax invoice (PRD-096).

Source of truth: docs/продажі/акт-виконаних-робіт.md («Скасування проведення і повторне проведення»). When the
register «ПДВ: перша подія» has an expense of a Tax Invoice for the act, the amounts (quantity, price, amount, VAT,
total, rate of the rows, the number of rows, taxation, currency, exchange rate) cannot be changed and the act cannot
be unposted; the fields without an effect on the amounts (comment, responsible, period, content) can.
"""

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.sales.doctype.service_act.service_act_registry import post_check, save_check
from beeone_app.sales.doctype.service_act.service_act_rows_form import TABLE

HEADER_FIELDS = ("vat_taxation", "currency", "exchange_rate", "exchange_multiplicity", "document_amount", "vat_amount")
ROW_NUMBERS = ("qty", "price", "amount", "vat_amount", "total")
ROW_FIELDS = ("vat_rate",)


def has_tax_invoice(doc) -> bool:
    if not doc.get("name"):
        return False
    return bool(
        frappe.db.exists(
            "VAT First Event",
            {
                "direction": "issued",
                "movement": "expense",
                "registrar_type": "Tax Invoice",
                "event_document_type": "Service Act",
                "event_document": doc.name,
            },
        )
    )


def _same_number(left, right) -> bool:
    return round(flt(left), 6) == round(flt(right), 6)


def amounts_changed(before, doc) -> bool:
    for name in HEADER_FIELDS:
        if name in ("vat_taxation", "currency"):
            if (before.get(name) or None) != (doc.get(name) or None):
                return True
        elif not _same_number(before.get(name), doc.get(name)):
            return True
    old_rows, new_rows = list(before.get(TABLE) or []), list(doc.get(TABLE) or [])
    if len(old_rows) != len(new_rows):
        return True
    for old, new in zip(old_rows, new_rows):
        if any(not _same_number(old.get(name), new.get(name)) for name in ROW_NUMBERS):
            return True
        if any((old.get(name) or None) != (new.get(name) or None) for name in ROW_FIELDS):
            return True
    return False


@save_check
def check_amounts_locked(doc):
    """Editing a posted act in place: a change of the amounts is refused when a tax invoice exists."""
    before = doc.get_doc_before_save() if hasattr(doc, "get_doc_before_save") else None
    if before is None or before.docstatus != 1 or doc.docstatus != 1:
        return
    if amounts_changed(before, doc) and has_tax_invoice(doc):
        frappe.throw(_("За актом складено податкову накладну"))


@post_check
def check_no_tax_invoice(doc):
    if has_tax_invoice(doc):
        frappe.throw(_("За актом складено податкову накладну"))


def check_unpost(doc):
    """Unposting is refused when a tax invoice exists (hook before_cancel)."""
    if has_tax_invoice(doc):
        frappe.throw(_("За актом складено податкову накладну"))
