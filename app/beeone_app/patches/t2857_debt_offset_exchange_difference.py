# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2857: management entries of the posted Debt Offset whose sides differ (documents moved from 1С), on existing sites.

Source of truth: docs/взаєморозрахунки/взаємозалік.md (А1), docs/фінанси/регістр-управлінський.md (УП-ВЗЛ-1, УП-ВЗЛ-6).

The patch T-2838 skipped the Debt Offset (`counter_claims`, `inter_organization`) whose debts of the customers and of the
suppliers are not equal in the accounting currency («суми боргів сторін не збігаються»): the document got no entries. The
difference between the sides is now the exchange difference (Дт 31.1 Кт 60 or Дт 70 Кт 30.1; «Доходи і витрати»:
`exchange_gain` / `exchange_loss`). For each posted Debt Offset that has no «Management Entry» the entries and the rows of
«Доходи і витрати» are built from the movements the document wrote to the settlement registers and replace the document's set
(a repeated run changes nothing). The totals of «Management Entry» are rebuilt at the end.
A document that cannot be built is logged in the Error Log and skipped, the rest go on.
"""

import frappe

DOCTYPE = "Debt Offset"
MANAGEMENT = "Management Entry"
INCOME_EXPENSE = "Income Expense"


def _read(register, name):
    from frappe.beeone.registers.record_set import RecordSet

    return RecordSet(register, DOCTYPE, name).read() if frappe.db.exists("Register", register) else []


def repost_document(name) -> bool:
    from frappe.beeone.registers import posting
    from frappe.beeone.registers.record_set import RecordSet, register_write

    from beeone_app.core.document import reflects_in_management
    from beeone_app.finance import management_postings

    doc = frappe.get_doc(DOCTYPE, name)
    if not reflects_in_management(doc):
        return False
    movements = {register: _read(register, name) for register in ("Customer Settlements", "Supplier Settlements")}
    entries = management_postings.debt_offset_entries(doc, movements)
    if not entries:
        return False
    moment = posting.document_moment(doc)
    with register_write():
        RecordSet(MANAGEMENT, DOCTYPE, name, moment).replace(entries)
        RecordSet(INCOME_EXPENSE, DOCTYPE, name, moment).replace(management_postings.debt_offset_income_expense(doc, entries))
    return True


def execute():
    if not (frappe.db.exists("DocType", "Document Movements") and frappe.db.exists("Register", MANAGEMENT)):
        return
    if not frappe.db.exists("Register", INCOME_EXPENSE):
        return
    from beeone_app.patches.t2838_management_entries_of_documents import declare_registers
    from beeone_app.purchases.purchase_documents_movements import _declare
    from beeone_app.settlements.doctype.debt_offset.debt_offset_settlement_movements import REGISTERS

    declare_registers()
    _declare(DOCTYPE, REGISTERS)
    done = set(
        frappe.db.sql_list("select distinct registrar from `tabManagement Entry` where registrar_type = %s", DOCTYPE)
    )
    changed = 0
    for name in frappe.get_all(DOCTYPE, filters={"docstatus": 1}, pluck="name", order_by="creation asc"):
        if name in done:
            continue
        savepoint = f"t2857_{frappe.generate_hash(length=8)}"
        frappe.db.savepoint(savepoint)
        try:
            changed += repost_document(name)
        except Exception:
            frappe.db.rollback(save_point=savepoint)
            frappe.log_error(title=f"T-2857: management entries of {DOCTYPE} {name}")
        else:
            frappe.db.release_savepoint(savepoint)
    if changed:
        from frappe.beeone import accounting_totals

        accounting_totals.rebuild(MANAGEMENT)
