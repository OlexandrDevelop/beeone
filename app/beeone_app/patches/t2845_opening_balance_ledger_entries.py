# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2845: the posted «Введення залишків» dated the day before the start of the ledger get their entries ВЗ-1…ВЗ-13.

Source of truth: docs/компанія/введення-початкових-залишків.md, docs/бухоблік/проводки-документів.md (ВЗ-*).
The ledger of the document is checked on the next day after its date (the start date of the accounting). Only the set of
the document in «Ledger Entry» is replaced, so a repeated run gives the same rows; a document that already has entries is
skipped. A document that cannot be rebuilt is logged in the Error Log and skipped.
"""

import frappe

DOCTYPE = "Opening Balance Entry"


def execute():
    if not (frappe.db.table_exists(DOCTYPE) and frappe.db.exists("Register", "Ledger Entry")):
        return
    from beeone_app.ledger.entry_writer import write_entries
    from beeone_app.ledger.postings.engine import _ensure_movements, ledger_entries

    frappe.flags.in_patch = True
    for name in frappe.get_all(DOCTYPE, filters={"docstatus": 1}, pluck="name", order_by="creation asc"):
        savepoint = f"t2845_{frappe.generate_hash(length=8)}"
        frappe.db.savepoint(savepoint)
        try:
            doc = frappe.get_doc(DOCTYPE, name)
            if not doc.get("reflect_in_ledger") or frappe.db.exists("Ledger Entry", {"registrar_type": DOCTYPE, "registrar": name}):
                frappe.db.release_savepoint(savepoint)
                continue
            _ensure_movements(DOCTYPE)
            write_entries(doc, ledger_entries(doc))
        except Exception:
            frappe.db.rollback(save_point=savepoint)
            frappe.log_error(title=f"T-2845: ledger entries of {DOCTYPE} {name}")
        else:
            frappe.db.release_savepoint(savepoint)
