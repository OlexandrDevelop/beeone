# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2839: management entries of the warehouse, trade and commission documents already posted, on existing sites.

Source of truth: docs/фінанси/регістр-управлінський.md, section «Склад, торгівля, комісія (T-2839)».

The posted Customer Return, Supplier Return, Stock Write-off, Stock Surplus, Stock Cost Adjustment, Landed Cost, Service
Act, Commission Agent Report and Consignor Report did not write «Management Entry». For each of them the entries are built
from the movements the document has already written to the registers of stock, income and expense, sales, purchases and
settlements (the same builders as at posting) and replace the set of the document in «Management Entry» only: no other
register is touched. Inventory Writedown writes no management entry. The totals of «Management Entry» are rebuilt at the end.
A document whose entries cannot be built is logged in the Error Log and skipped, the rest go on. Repeated runs give the
same entries: the set of a document is replaced, not added to.
"""

import frappe

MANAGEMENT = "Management Entry"


def repost_document(doctype, name) -> bool:
    """Replace the management entries of one posted document; returns False when its flag keeps it out of management."""
    from frappe.beeone.registers import posting
    from frappe.beeone.registers.record_set import RecordSet, register_write

    from beeone_app.core.document import reflects_in_management
    from beeone_app.finance import management_documents

    builder, registers = management_documents.DOCUMENTS[doctype]
    doc = frappe.get_doc(doctype, name)
    if not reflects_in_management(doc):
        return False
    movements = {
        register: RecordSet(register, doctype, name).read() for register in registers if frappe.db.exists("Register", register)
    }
    rows = getattr(management_documents, builder)(doc, movements)
    with register_write():
        RecordSet(MANAGEMENT, doctype, name, posting.document_moment(doc)).replace(rows)
    return True


def execute():
    if not (frappe.db.exists("DocType", "Document Movements") and frappe.db.exists("Register", MANAGEMENT)):
        return
    from beeone_app.finance import management_documents

    management_documents.ensure_movement_registers()
    changed = 0
    for doctype in management_documents.DOCUMENTS:
        if not frappe.db.table_exists(doctype):
            continue
        for name in frappe.get_all(doctype, filters={"docstatus": 1}, pluck="name", order_by="creation asc"):
            savepoint = f"t2839_{frappe.generate_hash(length=8)}"
            frappe.db.savepoint(savepoint)
            try:
                changed += repost_document(doctype, name)
            except Exception:
                frappe.db.rollback(save_point=savepoint)
                frappe.log_error(title=f"T-2839: management entries of {doctype} {name}")
            else:
                frappe.db.release_savepoint(savepoint)
    if changed:
        from frappe.beeone.registers import totals

        totals.rebuild_totals(frappe.get_doc("Register", MANAGEMENT))
