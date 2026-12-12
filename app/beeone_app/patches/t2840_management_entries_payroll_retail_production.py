# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2840: management entries (УП-НЗ, УП-РЧ, УП-РП, УП-РЗ, УП-ВИ) of the posted documents, on existing sites.

Source of truth: docs/фінанси/регістр-управлінський.md («зарплата», «роздріб», «виробництво»).

The posted Payroll Accrual, POS Receipt, POS Return, Retail Sales Report Doc and Production did not write «Management
Entry» (the account 33 had a debit balance: the payouts were posted, the accruals were not). For each of them the entries
are built from the movements the document has already written to the registers (the same builders as at posting) and
replace the set of the document in «Management Entry» only: no other register is touched. The totals of «Management
Entry» are rebuilt at the end. A document whose entries cannot be built is logged in the Error Log and skipped, the
rest go on. Repeated runs give the same entries: the set of a document is replaced, not added to.
"""

import frappe

MANAGEMENT = "Management Entry"

# document -> (builder, registers the builder reads)
DOCUMENTS = {
    "Payroll Accrual": ("payroll_accrual_entries", ("Payroll Register",)),
    "POS Receipt": ("retail_entries", ("Sales Register", "POS Cash Register", "Acquiring Settlements", "Stock")),
    "POS Return": ("retail_entries", ("Sales Register", "POS Cash Register", "Acquiring Settlements", "Stock")),
    "Retail Sales Report Doc": ("retail_entries", ("Sales Register", "Cash Balance", "Acquiring Settlements", "Stock")),
    "Production": ("production_entries", ("Stock", "Work In Progress")),
}


def declare_registers():
    """The register «Management Entry» among the registers of the five documents (idempotent)."""
    from beeone_app.manufacturing.doctype.production.production_movements import ensure_movement_registers as production
    from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual import ensure_movement_registers as payroll
    from beeone_app.retail.doctype.pos_return.pos_return_movements import ensure_movement_registers as pos_return
    from beeone_app.retail.doctype.retail_sales_report.retail_sales_report_movements import (
        ensure_movement_registers as retail_report,
    )
    from beeone_app.retail.posting_book import ensure_movement_registers as pos_receipt

    for declare in (payroll, pos_receipt, pos_return, retail_report, production):
        declare()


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
            savepoint = f"t2840_{frappe.generate_hash(length=8)}"
            frappe.db.savepoint(savepoint)
            try:
                changed += repost_document(doctype, name)
            except Exception:
                frappe.db.rollback(save_point=savepoint)
                frappe.log_error(title=f"T-2840: management entries of {doctype} {name}")
            else:
                frappe.db.release_savepoint(savepoint)
    if changed:
        from frappe.beeone.registers import totals

        totals.rebuild_totals(frappe.get_doc("Register", MANAGEMENT))
