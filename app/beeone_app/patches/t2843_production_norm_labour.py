# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2843: the norm of the operations of the posted Production goes to the cost from 70, not from 20.2.

Source of truth: docs/виробництво/виробництво.md, docs/фінанси/регістр-управлінський.md, docs/фінанси/закриття-місяця.md.

The posted Production whose labour is the norm of «Операції» (a disassembly, an assembly with `labour_source` = «За нормативом операцій»)
credited 20.2 with it though nothing debited 20.2. Its management entries (УП-ВИ-2 Кт 70) and the negative expense «Оплата праці»
of «Доходи і витрати» are written again from the work in progress the document already wrote (the same builders as at posting).
Only the set of the document in the two registers is replaced, so a repeated run gives the same rows.
"""

import frappe


def execute():
    if not (frappe.db.exists("DocType", "Document Movements") and frappe.db.exists("Register", "Management Entry")):
        return
    if not frappe.db.table_exists("Production"):
        return
    from beeone_app.patches.t2842_management_result_registers import repost_one

    changed = 0
    for name in frappe.get_all("Production", filters={"docstatus": 1}, pluck="name", order_by="creation asc"):
        savepoint = f"t2843_{frappe.generate_hash(length=8)}"
        frappe.db.savepoint(savepoint)
        try:
            changed += bool(repost_one("Production", name))
        except Exception:
            frappe.db.rollback(save_point=savepoint)
            frappe.log_error(title=f"T-2843: management entries / income and expense of Production {name}")
        else:
            frappe.db.release_savepoint(savepoint)
    if changed:
        from frappe.beeone.registers import totals

        totals.rebuild_totals(frappe.get_doc("Register", "Management Entry"))
