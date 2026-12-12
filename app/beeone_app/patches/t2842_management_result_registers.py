# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2842: the accounts 45 and 20.2, «Доходи і витрати» of the retail and cost-correction documents, on existing sites.

Source of truth: docs/фінанси/регістр-управлінський.md, docs/фінанси/закриття-місяця.md (А7), docs/фінанси/управлінський-план-рахунків.md.

1. The accounts 45 «Капітальні інвестиції» and 20.2 «Незавершене виробництво» are created.
2. УП-ПОМ-2, УП-ОР-1, УП-МД-1 of Asset Acquisition, Leased Asset Receipt, Asset Modernization move from 60 to 45 (an update
   of the account and of the subconto of the entry: the amount, the date and the registrar stay).
3. The posted Purchase Receipt and Sales Shipment with returnable packaging get the entries УП-ПН-3 / УП-ВН-3 (the deposit of the
   packaging, 20.1 equals «Запаси»).
4. The posted Payroll Accrual (rows with a production order: Дт 20.2 instead of 70) and Production (УП-ВИ-2: Кт 20.2) get their
   management entries again; «Доходи і витрати» of Production («other» costs), Stock Cost Adjustment (УП-КВ), Debt Adjustment
   (a write-off through the reserve), POS Receipt, POS Return, Retail Sales Report Doc and the surplus of Asset Acquisition is
   written for the documents that did not write it. Only the set of the document in the two registers is replaced, so a
   repeated run gives the same rows. The totals of «Management Entry» are rebuilt at the end.
A document that cannot be rebuilt is logged in the Error Log and skipped, the rest go on.
"""

import frappe

MANAGEMENT = "Management Entry"
INCOME_EXPENSE = "Income Expense"
RETAIL = ("POS Receipt", "POS Return", "Retail Sales Report Doc")
DECLARE = {
    "Production": [INCOME_EXPENSE],
    "Stock Cost Adjustment": [INCOME_EXPENSE],
    "Debt Adjustment": [INCOME_EXPENSE],
    "Asset Acquisition": [INCOME_EXPENSE],
    "POS Receipt": [INCOME_EXPENSE],
    "POS Return": [INCOME_EXPENSE],
    "Retail Sales Report Doc": [INCOME_EXPENSE],
}
# registers the retail builders read
RETAIL_REGISTERS = {
    "POS Receipt": ("Sales Register", "POS Cash Register", "Acquiring Settlements", "Stock"),
    "POS Return": ("Sales Register", "POS Cash Register", "Acquiring Settlements", "Stock"),
    "Retail Sales Report Doc": ("Sales Register", "Cash Balance", "Acquiring Settlements", "Stock"),
}
CAPITAL_ENTRIES = (
    # (registrar type, content mask, side that was 60)
    ("Asset Acquisition", "Введення в експлуатацію", "credit"),
    ("Leased Asset Receipt", "УП-ОР-1%", "debit"),
    ("Asset Modernization", "Модернізація майна", "credit"),
)


def _replace(register, doctype, name, doc, rows):
    from frappe.beeone.registers import posting
    from frappe.beeone.registers.record_set import RecordSet, register_write

    with register_write():
        RecordSet(register, doctype, name, posting.document_moment(doc)).replace(rows)


def _read(register, doctype, name):
    from frappe.beeone.registers.record_set import RecordSet

    return RecordSet(register, doctype, name).read() if frappe.db.exists("Register", register) else []


def move_capital_entries() -> int:
    """60 → 45 in the entries of the capital investments; the subconto of the account 60 (item, line) is cleared."""
    changed = 0
    for registrar_type, mask, side in CAPITAL_ENTRIES:
        sub = ", ".join(f"subconto_{side}_type_{n} = null, subconto_{side}_{n} = null" for n in (1, 2, 3))
        count = frappe.db.sql(
            f"select count(*) from `tabManagement Entry` where registrar_type = %s and content like %s and {side}_account = '60'",  # noqa: S608
            (registrar_type, mask),
        )[0][0]
        if count:
            frappe.db.sql(
                f"update `tabManagement Entry` set {side}_account = '45', {sub} "  # noqa: S608
                f"where registrar_type = %s and content like %s and {side}_account = '60'",
                (registrar_type, mask),
            )
        changed += count
    return changed


def repost_one(doctype, name) -> bool:
    from beeone_app.core.document import reflects_in_management
    from beeone_app.finance import management_postings

    doc = frappe.get_doc(doctype, name)
    if doctype in RETAIL:
        movements = {r: _read(r, doctype, name) for r in RETAIL_REGISTERS[doctype]}
        if reflects_in_management(doc):
            entries = management_postings.retail_entries(doc, movements)
            _replace(MANAGEMENT, doctype, name, doc, entries)
            _replace(INCOME_EXPENSE, doctype, name, doc, management_postings.retail_income_expense(doc, entries))
        return True
    if doctype in ("Purchase Receipt", "Sales Shipment"):
        # УП-ПН-3 / УП-ВН-3: the deposit of the returnable packaging is added to the set of the document
        if doctype == "Purchase Receipt":
            from beeone_app.purchases.doctype.purchase_receipt.purchase_receipt import packaging_movements
        else:
            from beeone_app.sales.doctype.sales_shipment.sales_shipment import packaging_movements
        stock = packaging_movements(doc).get("Stock") or []
        if not stock or not reflects_in_management(doc):
            return False
        system = {"name", "creation", "modified", "modified_by", "owner", "docstatus", "idx", "registrar_type", "registrar",
            "posting_date"}
        fields = {c for c in frappe.db.get_table_columns(MANAGEMENT) if c not in system and not c.startswith("_")}
        kept = [
            {key: value for key, value in row.items() if key in fields}
            for row in _read(MANAGEMENT, doctype, name)
            if not str(row.get("content") or "").startswith(("УП-ПН-3", "УП-ВН-3"))
        ]
        entries = management_postings.packaging_entries(doc, stock, supplier=doctype == "Purchase Receipt")
        _replace(MANAGEMENT, doctype, name, doc, kept + entries)
        return True
    if doctype == "Payroll Accrual":
        from beeone_app.patches.t2840_management_entries_payroll_retail_production import repost_document

        return repost_document(doctype, name)
    if doctype == "Production":
        from beeone_app.patches.t2840_management_entries_payroll_retail_production import repost_document

        repost_document(doctype, name)
        wip = {"Work In Progress": _read("Work In Progress", doctype, name)}
        _replace(INCOME_EXPENSE, doctype, name, doc, management_postings.production_income_expense(doc, wip))
        return True
    if doctype == "Stock Cost Adjustment":
        from beeone_app.inventory.doctype.stock_cost_adjustment.stock_cost_adjustment import income_expense_rows

        _replace(INCOME_EXPENSE, doctype, name, doc, income_expense_rows(doc, _read("Stock", doctype, name)))
        return True
    if doctype == "Debt Adjustment":
        from beeone_app.settlements.doctype.debt_adjustment.debt_adjustment_movements import _income_rows

        _replace(INCOME_EXPENSE, doctype, name, doc, _income_rows(doc))
        return True
    if doctype == "Asset Acquisition":
        from beeone_app.assets import asset_movements

        _replace(INCOME_EXPENSE, doctype, name, doc, asset_movements._surplus_income(doc, asset_movements.rows_of(doc)))
        return True
    return False


def execute():
    from beeone_app.finance.data.management_accounts import ensure_management_accounts

    ensure_management_accounts()
    if not (frappe.db.exists("DocType", "Document Movements") and frappe.db.exists("Register", MANAGEMENT)):
        return
    from beeone_app.purchases.purchase_documents_movements import _declare

    for doctype, registers in DECLARE.items():
        if frappe.db.table_exists(doctype):
            _declare(doctype, registers)
    changed = move_capital_entries()
    for doctype in ("Purchase Receipt", "Sales Shipment", "Payroll Accrual", "Production", "Stock Cost Adjustment", "Debt Adjustment", "Asset Acquisition", *RETAIL):
        if not frappe.db.table_exists(doctype):
            continue
        for name in frappe.get_all(doctype, filters={"docstatus": 1}, pluck="name", order_by="creation asc"):
            savepoint = f"t2842_{frappe.generate_hash(length=8)}"
            frappe.db.savepoint(savepoint)
            try:
                changed += bool(repost_one(doctype, name))
            except Exception:
                frappe.db.rollback(save_point=savepoint)
                frappe.log_error(title=f"T-2842: management entries / income and expense of {doctype} {name}")
            else:
                frappe.db.release_savepoint(savepoint)
    if changed:
        from frappe.beeone.registers import totals

        totals.rebuild_totals(frappe.get_doc("Register", MANAGEMENT))
