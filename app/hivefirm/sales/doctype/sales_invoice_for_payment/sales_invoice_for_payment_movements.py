# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Invoice for Payment: movements of the register «Invoices for Payment Register» (PRD-045).

Source of truth: docs/продажі/рахунок-на-оплату.md («Рухи по регістрах», «Скасування проведення і повторне проведення»).
A posted invoice writes one receipt from the header: the amount to pay in the document currency (no conversion) and the
due date. A zero amount is dropped by the platform (FND-006). No balance control (overpayment is allowed); no other
register is written. Unposting deletes the row (the closed period check is PRD-044); payments do not block it. Editing
in place (П17) rewrites the movements in one step by the base document.
"""

from hivefirm.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_registry import movements

REGISTER = "Invoices for Payment Register"


@movements(REGISTER)
def invoices_register(doc):
    return [
        {
            "organization": doc.organization,
            "invoice": doc.name,
            "counterparty": doc.counterparty,
            "currency": doc.currency,
            "amount": round(float(doc.get("document_amount") or 0), 2),
            "due_date": doc.get("due_date"),
            "direction": "receipt",
        }
    ]
