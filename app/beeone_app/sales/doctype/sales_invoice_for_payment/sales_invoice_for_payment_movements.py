# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Sales Invoice for Payment: movements of the register «Invoices for Payment Register» (PRD-045).

Source of truth: docs/продажі/рахунок-на-оплату.md («Рухи по регістрах», «Скасування проведення і повторне проведення»).
A posted invoice writes one receipt from the header: the amount to pay in the document currency (no conversion) and the
due date. A zero amount is dropped by the platform (FND-006). No balance control (overpayment is allowed); no other
register is written. Unposting deletes the row (the closed period check is PRD-044); payments do not block it. Editing
in place (П17) rewrites the movements in one step by the base document.
"""

import frappe

from beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_registry import movements

DOCTYPE = "Sales Invoice for Payment"
REGISTER = "Invoices for Payment Register"


def ensure_movement_registers():
    """Declare the register the document writes (idempotent; the register must exist)."""
    if not frappe.db.exists("DocType", "Document Movements") or not frappe.db.exists("Register", REGISTER):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    if REGISTER in current:
        return
    from beeone_app.hooks import ensure_document_movements

    # T-2779: «Payment Calendar» (the payment schedule) is added by settlements.payment_schedule and kept here
    ensure_document_movements(DOCTYPE, [REGISTER] + [name for name in current if name != REGISTER])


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
