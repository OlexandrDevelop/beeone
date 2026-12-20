# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Tax Invoice Adjustment: checks at posting and movements (T-2263).

Source of truth: docs/пдв/розрахунок-коригування.md («Перевірки при записі і проведенні», «Рухи по регістрах»):
* «ПДВ: податкові зобов'язання»: a turnover per (VAT rate, operation class of the invoice) with `delta_base` /
  `delta_vat` as they are (a decrease is negative; the amounts of the rows are already in hryvnias at the rate of the
  invoice); the period of an increase is the month of `adjustment_date`, of a decrease - the month of `erpn_reg_date`
  once it is registered (PKU art. 192.1: a decrease is reflected in the period of the registration of the calculation
  in the ERPN; until then the month of `adjustment_date`, the report skips it); `registered` is set when the ERPN
  status is «Зареєстровано» (A2). The row is rewritten when the ERPN status changes (`refresh_liabilities`, T-3029);
* «ПДВ: перша подія»: only for the reason «Скасування»: a receipt that reopens the first event the invoice has closed
  (the expense rows of the invoice in the register, repeated with the opposite sign);
* the entries ПДВ-3 (Дт 643 Кт 641) are written by the ledger subsystem (ledger/postings/vat_adjustment.py).
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import flt, get_first_day, getdate

DOCTYPE = "Tax Invoice Adjustment"
VAT_LIABILITIES = "VAT Liabilities"
VAT_FIRST_EVENT = "VAT First Event"
MOVEMENT_REGISTERS = [VAT_LIABILITIES, VAT_FIRST_EVENT]
CENT = Decimal("0.01")
# `erpn_status` values after which the unposting is forbidden («Скасування проведення і повторне проведення»)
SENT_STATUSES = ("sent", "registered")
# the sign the amounts must have by `operation_kind`
SIGNS = {"decrease": -1, "increase": 1, "cancellation": -1}
SIGN_TEXT = {-1: "від'ємною", 1: "додатною"}
KIND_TITLES = {"decrease": "Зменшення", "increase": "Збільшення", "cancellation": "Скасування операції"}


def ensure_movement_registers():
    """Declare the registers the document writes (idempotent; only the registers that exist)."""
    from beeone_app.purchases.purchase_documents_movements import _declare

    _declare(DOCTYPE, MOVEMENT_REGISTERS)


def _money(value) -> float:
    return float(Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP))


def recalculate(doc):
    """`delta_base` / `delta_vat` of the document are the sums of the rows."""
    doc.delta_base = _money(sum(Decimal(str(r.get("delta_base") or 0)) for r in doc.get("items") or []))
    doc.delta_vat = _money(sum(Decimal(str(r.get("delta_vat") or 0)) for r in doc.get("items") or []))


def check_before_posting(doc):
    """Checks at posting, in the order of the docs table; the first failed one is thrown."""
    rows = doc.get("items") or []
    if frappe.flags.get("in_migration_utp"):
        # the adjustments of the 1С history were filed as they are: rows of both signs, a zero total
        if not any(flt(row.get("delta_base")) or flt(row.get("delta_vat")) for row in rows):
            frappe.throw(_("Розрахунок коригування не змінює суми"))
        return
    if not rows or not (flt(doc.delta_base) or flt(doc.delta_vat)):
        frappe.throw(_("Розрахунок коригування не змінює суми"))
    sign = SIGNS.get(doc.get("operation_kind"))
    if sign:
        for row in rows:
            for field in ("delta_base", "delta_vat"):
                if flt(row.get(field)) * sign < 0:
                    frappe.throw(
                        _("Для виду „{0}“ сума коригування має бути {1}").format(
                            _(KIND_TITLES[doc.operation_kind]), _(SIGN_TEXT[sign])
                        )
                    )
    if sign == -1:
        for row in rows:
            if flt(row.get("qty_after")) > flt(row.get("qty_before")):
                frappe.throw(_("У рядку {0} кількість після перевищує кількість до коригування").format(row.idx))


def check_before_unpost(doc):
    if doc.get("erpn_status") in SENT_STATUSES:
        frappe.throw(_("РК надіслано до ЄРПН: скасування проведення неможливе"))


def operation_classes(doc):
    """{vat_rate: operation_class} of the invoice: the receipts of the register written by it; a rate the invoice
    has no receipt for is classified by the rate."""
    found = frappe.db.sql(
        """select vat_rate, operation_class from `tabVAT Liabilities`
           where tax_document_type = 'Tax Invoice' and tax_document = %s and movement = 'receipt'
           order by creation, name""",
        doc.get("tax_invoice"),
    )
    return {rate: operation_class for rate, operation_class in found}


def _class_by_rate(vat_rate):
    from beeone_app.vat.doctype.tax_invoice.tax_invoice import vat_kind_and_percent

    kind, percent = vat_kind_and_percent(vat_rate)
    if kind in ("exempt", "not_object"):
        return kind
    if percent <= 0:
        return "zero_other"
    return "taxable_main" if percent == 20 else "taxable_other"


def liabilities_rows(doc):
    classes = operation_classes(doc)
    groups = {}
    for row in doc.get("items") or []:
        total = groups.setdefault(row.vat_rate, [Decimal(0), Decimal(0)])
        total[0] += Decimal(str(row.get("delta_base") or 0))
        total[1] += Decimal(str(row.get("delta_vat") or 0))
    registered_date = doc.get("erpn_reg_date")
    registered = doc.get("erpn_status") == "registered"

    def period(base, vat):
        decrease = base <= 0 and vat <= 0
        return get_first_day(registered_date if decrease and registered and registered_date else doc.adjustment_date)

    return [
        {
            "organization": doc.organization,
            "tax_period": period(base, vat),
            "counterparty": doc.counterparty,
            "vat_rate": rate,
            "operation_class": classes.get(rate) or _class_by_rate(rate),
            "tax_document_type": DOCTYPE,
            "tax_document": doc.name,
            "base": _money(base),
            "vat_amount": _money(vat),
            "registered": 1 if registered else 0,
            "registered_date": getdate(registered_date) if registered_date else None,
            "invoice_number": doc.get("adjustment_number"),
            "movement": "receipt",
        }
        for rate, (base, vat) in groups.items()
        if base or vat
    ]


def first_event_rows(doc):
    """Cancellation: the expense of the first event made by the invoice is returned (a receipt of the same keys)."""
    if doc.get("operation_kind") != "cancellation" and doc.get("adjustment_reason") != "cancellation":
        return []
    closed = frappe.db.sql(
        """select direction, counterparty, contract, event_document_type, event_document, vat_rate, event_kind,
                  event_date, line_no, base, vat_amount
           from `tabVAT First Event`
           where registrar_type = 'Tax Invoice' and registrar = %s and movement = 'expense'
           order by creation, name""",
        doc.get("tax_invoice"),
        as_dict=True,
    )
    return [
        {
            "organization": doc.organization,
            "direction": row.direction,
            "counterparty": row.counterparty,
            "contract": row.contract,
            "event_document_type": row.event_document_type,
            "event_document": row.event_document,
            "vat_rate": row.vat_rate,
            "event_kind": row.event_kind,
            "event_date": row.event_date,
            "base": -flt(row.base, 2),
            "vat_amount": -flt(row.vat_amount, 2),
            "movement": "receipt",
            **({"line_no": row.line_no} if row.line_no else {}),
        }
        for row in closed
    ]


def make_movements(doc):
    return {VAT_LIABILITIES: liabilities_rows(doc), VAT_FIRST_EVENT: first_event_rows(doc)}


def refresh_liabilities(name):
    """Rewrite the «ПДВ: податкові зобов'язання» rows of a posted adjustment after its ERPN status / registration date
    changed (a receipt of ДПС or a manual registration): `registered`, `registered_date` and the period of a decrease
    (the month of the registration, PKU art. 192.1). Only this register is replaced; the entries stay as they are."""
    from frappe.beeone.registers import posting
    from frappe.beeone.registers.record_set import RecordSet, register_write

    if frappe.db.get_value(DOCTYPE, name, "docstatus") != 1:
        return
    frappe.clear_document_cache(DOCTYPE, name)
    doc = frappe.get_doc(DOCTYPE, name)
    with register_write():
        RecordSet(VAT_LIABILITIES, DOCTYPE, name, posting.document_moment(doc)).replace(liabilities_rows(doc))
