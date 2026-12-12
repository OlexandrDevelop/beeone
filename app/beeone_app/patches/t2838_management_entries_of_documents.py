# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2838: management entries (УП-АЗ, УП-ПК, УП-ПМК, УП-ВЗЛ, УП-КБ) of the posted documents, on existing sites.

Source of truth: docs/фінанси/регістр-управлінський.md («гроші», «взаєморозрахунки»).

The posted Expense Report, Card Payment, Cash Transfer, Debt Offset and Debt Adjustment did not write «Management Entry».
For each of them the entries are built from the movements the document has already written to the registers of
settlements, cash, stock and income and expense (the same builders as at posting) and replace the set of the document in
«Management Entry» only: no other register is touched. The totals of «Management Entry» are rebuilt at the end.
A document whose entries cannot be built (e.g. a deleted contract) is logged in the Error Log and skipped, the rest go on.
Repeated runs give the same entries: the set of a document is replaced, not added to.
"""

import frappe

MANAGEMENT = "Management Entry"

# document -> (builder, registers the builder reads)
DOCUMENTS = {
    "Expense Report": ("expense_report_entries", ("Stock", "Income Expense", "Supplier Settlements", "Advance Holder Settlements")),
    "Card Payment": ("card_payment_entries", ("Customer Settlements", "Acquiring Settlements")),
    "Cash Transfer": ("cash_transfer_entries", ("Cash Balance",)),
    "Debt Offset": ("debt_offset_entries", ("Customer Settlements", "Supplier Settlements")),
    "Debt Adjustment": ("debt_adjustment_entries", ("Customer Settlements", "Supplier Settlements")),
}


def declare_registers():
    """The register «Management Entry» among the registers of the five documents (idempotent)."""
    from beeone_app.money.doctype.card_payment.card_payment import ensure_movement_registers as card_payment
    from beeone_app.money.doctype.expense_report.expense_report import ensure_movement_registers as expense_report
    from beeone_app.purchases.purchase_documents_movements import _declare
    from beeone_app.settlements.doctype.debt_adjustment.debt_adjustment_movements import REGISTERS as adjustment
    from beeone_app.settlements.doctype.debt_offset.debt_offset_settlement_movements import REGISTERS as offset

    expense_report()
    card_payment()
    _declare("Cash Transfer", [MANAGEMENT])
    _declare("Debt Offset", offset)
    _declare("Debt Adjustment", adjustment)


def repost_document(doctype, name) -> bool:
    """Replace the management entries of one posted document; returns False when it has none to write by its flag."""
    from frappe.beeone.registers import posting
    from frappe.beeone.registers.record_set import RecordSet, register_write

    from beeone_app.core.document import reflects_in_management
    from beeone_app.finance import management_postings

    builder, registers = DOCUMENTS[doctype]
    doc = frappe.get_doc(doctype, name)
    if not reflects_in_management(doc):
        return False
    movements = {
        register: RecordSet(register, doctype, name).read() for register in registers if frappe.db.exists("Register", register)
    }
    rows = getattr(management_postings, builder)(doc, movements)
    with register_write():
        RecordSet(MANAGEMENT, doctype, name, posting.document_moment(doc)).replace(rows)
    return True


def execute():
    if not (frappe.db.exists("DocType", "Document Movements") and frappe.db.exists("Register", MANAGEMENT)):
        return
    declare_registers()
    changed = 0
    for doctype in DOCUMENTS:
        if not frappe.db.table_exists(doctype):
            continue
        for name in frappe.get_all(doctype, filters={"docstatus": 1}, pluck="name", order_by="creation asc"):
            savepoint = f"t2838_{frappe.generate_hash(length=8)}"
            frappe.db.savepoint(savepoint)
            try:
                changed += repost_document(doctype, name)
            except Exception:
                frappe.db.rollback(save_point=savepoint)
                frappe.log_error(title=f"T-2838: management entries of {doctype} {name}")
            else:
                frappe.db.release_savepoint(savepoint)
    if changed:
        from frappe.beeone.registers import totals

        totals.rebuild_totals(frappe.get_doc("Register", MANAGEMENT))
