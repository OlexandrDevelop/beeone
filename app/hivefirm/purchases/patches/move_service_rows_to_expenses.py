# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2265: service rows of the table «Запаси» of the Purchase Receipt move to the table «Витрати».

Source of truth: docs/закупівлі/прибуткова-накладна.md («Відкриті питання», Рішення T-925): services are no longer entered
in «Запаси». The rows keep their quantity, price, VAT and content; the expense article is «Інші витрати» (the article the
rows of services were written under before). Idempotent: only the service rows that still sit in «Запаси» move; the totals of
the documents do not change (they sum all the tables); the movements of the posted documents are rewritten.
"""

import frappe

CHILD = "Purchase Receipt Item"
TARGET = "Purchase Receipt Expense"
PARENT = "Purchase Receipt"
COLUMNS = ("qty", "price", "amount", "vat_rate", "vat_amount", "total", "content")


def _expense_article():
    found = frappe.db.get_value("Income Expense Item", {"predefined_id": "other_expenses"}, "name")
    return found or frappe.db.get_value("Income Expense Item", {"item_kind": "expense", "is_group": 0}, "name")


def _service_rows():
    return frappe.db.sql(
        'SELECT r."name", r."parent" FROM "tabPurchase Receipt Item" r JOIN "tabItem" i ON i."name" = r."item" '
        "WHERE i.\"item_type\" = 'service' AND r.\"parenttype\" = 'Purchase Receipt' AND r.\"parentfield\" = 'inventory' "
        'ORDER BY r."parent", r."idx"'
    )


def execute():
    if not (frappe.db.table_exists(CHILD) and frappe.db.table_exists(TARGET)):
        return
    article = _expense_article()
    rows = _service_rows()
    if not rows or not article:
        return
    parents = []
    for name, parent in rows:
        source = frappe.db.get_value(CHILD, name, ("item", "owner", "creation", "modified", "modified_by", "docstatus", *COLUMNS), as_dict=True)
        count = frappe.db.count(TARGET, {"parent": parent, "parenttype": PARENT, "parentfield": "expenses"})
        frappe.get_doc(
            {
                "doctype": TARGET,
                "name": frappe.generate_hash(length=10),
                "parent": parent,
                "parenttype": PARENT,
                "parentfield": "expenses",
                "idx": count + 1,
                "owner": source.owner,
                "creation": source.creation,
                "modified": source.modified,
                "modified_by": source.modified_by,
                "docstatus": source.docstatus,
                "expense_item": source.item,
                "income_expense_item": article,
                **{column: source.get(column) for column in COLUMNS},
            }
        ).db_insert()
        frappe.db.delete(CHILD, {"name": name})
        if parent not in parents:
            parents.append(parent)
    for parent in parents:
        for position, name in enumerate(frappe.get_all(CHILD, {"parent": parent, "parentfield": "inventory"}, pluck="name", order_by="idx asc"), start=1):
            frappe.db.set_value(CHILD, name, "idx", position, update_modified=False)
        if frappe.db.get_value(PARENT, parent, "docstatus") == 1:
            try:
                frappe.get_doc(PARENT, parent).repost()
            except Exception:
                frappe.log_error(title=f"Repost of {parent} after moving the service rows to «Витрати» failed")
