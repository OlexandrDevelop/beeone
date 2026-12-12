# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Create on the basis, the commands of the subsystem «ПДВ» (PDV-02-1, PDV-04-1).

Source of truth: docs/пдв/податкова-накладна.md («Введення на підставі»): Bank Receipt / Cash Receipt → Tax Invoice
(«За оплатою», one row per VAT rate), Tax Invoice → Tax Invoice Adjustment. The documents are filled by the rules of the form
(`tax_invoice_form.fill_by_base`, `tax_invoice_adjustment_form.fill_by_invoice`); the registration in the platform `BASIS`
is in `beeone_app/vat/platform.py`.
"""

import frappe
from frappe import _

TAX_INVOICE = "Tax Invoice"
ADJUSTMENT = "Tax Invoice Adjustment"
PAYMENT_TYPES = ("Bank Receipt", "Cash Receipt")


@frappe.whitelist()
def make_tax_invoice_by_payment(source_doctype, source_name):
    """A draft «За оплатою» invoice of a posted payment from the customer."""
    if source_doctype not in PAYMENT_TYPES:
        frappe.throw(_("Документ-основа не підтримується: {0}").format(source_doctype))
    from beeone_app.vat.doctype.tax_invoice.tax_invoice_form import fill_by_base

    doc = frappe.new_doc(TAX_INVOICE)
    doc.operation_kind = "prepayment"
    doc.base_document_type = source_doctype
    doc.base_document = source_name
    fill_by_base(doc)
    return doc


@frappe.whitelist()
def make_adjustment(source_name):
    """A draft adjustment calculation of a registered invoice: the header and the rows (A1)."""
    from beeone_app.vat.doctype.tax_invoice_adjustment.tax_invoice_adjustment_form import fill_by_invoice

    doc = frappe.new_doc(ADJUSTMENT)
    doc.tax_invoice = source_name
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    doc.adjustment_date = frappe.utils.nowdate()
    fill_by_invoice(doc)
    return doc


def basis_entries() -> list[dict]:
    module = "beeone_app.vat.doctype.tax_invoice.tax_invoice_basis"
    entries = [
        {
            "source": source,
            "target": TAX_INVOICE,
            "label": "Податкова накладна",
            "method": f"{module}.make_tax_invoice_by_payment",
            "args": {"source_doctype": "{doctype}", "source_name": "{name}"},
            "submitted": 1,
            "when": {"operation_kind": ["customer_payment"]},
        }
        for source in PAYMENT_TYPES
    ]
    # T-2836: the invoice «на себе» of the compensating liability / the minimum base of a posted document
    entries += [
        {
            "source": source,
            "target": TAX_INVOICE,
            "label": "ПН «на себе»",
            "method": "beeone_app.vat.doctype.tax_invoice.tax_invoice_self.make_self_invoice",
            "args": {"source_doctype": "{doctype}", "source_name": "{name}"},
            "submitted": 1,
        }
        for source in ("Stock Write-off", "Stock Transfer", "Asset Disposal", "Sales Shipment")
    ]
    entries.append(
        {
            "source": TAX_INVOICE,
            "target": ADJUSTMENT,
            "label": "Розрахунок коригування",
            "method": f"{module}.make_adjustment",
            "args": {"source_name": "{name}"},
            "submitted": 1,
            "when": {"erpn_status": ["registered"]},
        }
    )
    return entries
