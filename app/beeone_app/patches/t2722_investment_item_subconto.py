"""T-2722: рахунки капітальних інвестицій 152 / 153 і їхні субрахунки ведуться ще й за номенклатурою і складом, як у 1С
(субконто «Номенклатура», «Партії»): обладнання, придбане для введення в експлуатацію, лежить на 1521 / 1531 як товар.
Лише додає відсутні види субконто після наявних і кількісний облік; повторюваний."""

import frappe

ACCOUNTS = ("152", "153", "1521", "1522", "1531", "1532")
KINDS = ("item", "warehouse")


def execute():
    for code in ACCOUNTS:
        if not frappe.db.exists("Ledger Account", code):
            continue
        frappe.db.set_value("Ledger Account", code, "quantity_accounting", 1, update_modified=False)
        doc = frappe.get_doc("Ledger Account", code)
        have = {row.subconto_kind for row in doc.subconto}
        missing = [kind for kind in KINDS if kind not in have and frappe.db.exists("Subconto Kind", kind)]
        if not missing:
            frappe.clear_document_cache("Ledger Account", code)
            continue
        # предвизначений рахунок форма не змінює: оновлення плану рахунків — напряму, рядками після наявних
        for position, kind in enumerate(missing, start=len(doc.subconto) + 1):
            frappe.get_doc({"doctype": "Ledger Account Subconto", "parent": code, "parenttype": "Ledger Account",
                "parentfield": "subconto", "idx": position, "subconto_kind": kind, "turnover_only": 0}).db_insert()
        frappe.clear_document_cache("Ledger Account", code)
