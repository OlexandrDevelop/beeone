# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Retail Sales Report Doc of a closed shift (docs/роздріб/звіт-про-роздрібні-продажі.md, А1; ROZ-155)."""

import frappe
from frappe.utils import flt, nowdate, nowtime

from beeone_app.retail.basis import make_retail_report_from_shift

REPORT = "Retail Sales Report Doc"
SAVEPOINT = "retail_report_create"
ROW_KEY = ("item", "item_variant", "batch", "price", "vat_rate")
HEADER_FROM_RECEIPT = ("counterparty", "contract", "price_type", "vat_taxation", "amount_includes_vat", "business_line")


def _documents(doctype, shift):
    names = frappe.get_all(
        doctype, filters={"shift": shift, "receipt_status": "fiscalized", "docstatus": 1}, pluck="name", order_by="creation asc"
    )
    return [frappe.get_doc(doctype, name) for name in names]


def _rows(receipts, returns):
    """Fold of the «Запаси» rows by (item, variant, batch, price, VAT rate); a return counts negative."""
    folded = {}
    for sign, docs in ((1, receipts), (-1, returns)):
        for doc in docs:
            for row in doc.get("inventory") or []:
                key = tuple(row.get(f) or None for f in ROW_KEY)
                line = folded.setdefault(
                    key, {"uom": row.uom, "conversion_factor": row.get("conversion_factor") or 1, "qty": 0, "amount": 0, "vat_amount": 0, "total": 0}
                )
                line["qty"] += sign * flt(row.qty)
                for field in ("amount", "vat_amount", "total"):
                    line[field] += sign * flt(row.get(field))
    result = []
    for key, line in folded.items():
        if not line["qty"] and not line["total"]:
            continue
        result.append({**dict(zip(ROW_KEY, key)), **line})
    return result


def _card_payments(receipts, returns):
    """Card payments of the shift by acquiring agreement (a return reduces the sum)."""
    sums = {}
    for sign, docs in ((1, receipts), (-1, returns)):
        for doc in docs:
            contract = doc.get("acquiring_contract")
            if not contract:
                contract = frappe.db.get_value("POS Receipt", doc.get("receipt"), "acquiring_contract") if doc.doctype == "POS Return" else None
            for row in doc.get("payments") or []:
                if row.payment_kind == "card" and contract:
                    sums[contract] = sums.get(contract, 0) + sign * flt(row.amount)
    return [{"acquiring_contract": contract, "amount": amount} for contract, amount in sums.items() if amount > 0]


def create_retail_report(shift):
    """Create and post the automated report of the shift; a failure leaves the closed shift as it is."""
    if frappe.db.exists(REPORT, {"shift": shift, "docstatus": ["<", 2]}):
        return None
    receipts, returns = _documents("POS Receipt", shift), _documents("POS Return", shift)
    if not receipts:
        return None
    frappe.db.savepoint(SAVEPOINT)
    try:
        doc = make_retail_report_from_shift(shift)
        doc.posting_date, doc.posting_time = nowdate(), nowtime()
        for field in HEADER_FROM_RECEIPT:
            doc.set(field, receipts[0].get(field))
        doc.set("inventory", _rows(receipts, returns))
        doc.set("card_payments", _card_payments(receipts, returns))
        doc.document_amount = sum(flt(r.total) for r in doc.inventory)
        doc.vat_amount = sum(flt(r.vat_amount) for r in doc.inventory)
        doc.insert(ignore_permissions=True)
        doc.submit()
        frappe.db.set_value("POS Shift", shift, "retail_report", doc.name)
        return doc.name
    except Exception:
        frappe.db.rollback(save_point=SAVEPOINT)
        frappe.log_error(title=f"Retail Sales Report of the shift {shift}")
        frappe.msgprint(frappe._("Звіт про роздрібні продажі не створено: створіть його вручну зі зміни"), indicator="orange")
        return None
