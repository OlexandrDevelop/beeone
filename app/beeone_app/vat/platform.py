"""Платформні змінні підсистеми «пдв» (vat)."""

DESK = {
    "vat": [
        {"doctype": "Tax Invoice", "subsection": "Податкові накладні"},
        {"doctype": "Incoming Tax Invoice", "subsection": "Податкові накладні"},
        {"doctype": "Tax Invoice Generation", "type": "page", "target": "tax-invoice-generation", "subsection": "Податкові накладні"},
    ]
}

# A posted Tax Invoice is edited in place (ERPN status, registration data).
POSTED_EDITABLE = ["Tax Invoice", "Incoming Tax Invoice"]

# Create on the basis: payment from the customer → Tax Invoice («За оплатою»), registered Tax Invoice → Tax Invoice Adjustment.
from beeone_app.vat.doctype.tax_invoice.tax_invoice_basis import basis_entries  # noqa: E402

BASIS = basis_entries()

# T-2548: the register of tax invoices had no menu command
DESK["vat"].append({"doctype": "Tax Invoice Register", "subsection": "Реєстр і звіти з ПДВ", "column": "reps"})
