# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Patch: the legacy limit and term of the contracts become a credit line and payment terms (T-2779).

Source of truth: docs/контрагенти/договори-контрагентів.md (А6). For every contract, directly in the tables (the checks
of the contract are not run, old data may not pass them): `credit_limit` > 0 without a line in the settlement currency
(empty — the accounting currency) → a line with that limit, the mode of the constant `credit_limit_control`, no overdue
control; `payment_term_days` > 0 without `payment_terms` → the terms «100 % через N дн.». The old values are kept. A
line already in that currency (entered by hand) is not overwritten; a second run adds nothing.
"""

import frappe

CONTRACT = "Counterparty Contract"
LINE = "Contract Credit Line"


def execute():
    if not frappe.db.table_exists(LINE) or not frappe.db.table_exists("Payment Terms"):
        return
    from beeone_app.company.settings import get_setting
    from beeone_app.counterparties.credit_lines import TABLE, default_mode
    from beeone_app.counterparties.doctype.payment_terms.payment_terms import terms_for_days

    national = get_setting("accounting_currency")
    mode = default_mode()
    contracts = frappe.db.sql(
        f'''SELECT "name", "settlement_currency", "credit_limit", "payment_term_days", "payment_terms"
        FROM "tab{CONTRACT}"
        WHERE COALESCE("credit_limit", 0) > 0 OR (COALESCE("payment_term_days", 0) > 0 AND COALESCE("payment_terms", '') = '')''',
        as_dict=True,
    )
    terms_by_days = {}
    for contract in contracts:
        if (contract.credit_limit or 0) > 0:
            currency = contract.settlement_currency or national
            lines = frappe.get_all(LINE, filters={"parent": contract.name, "parenttype": CONTRACT, "parentfield": TABLE},
                                   fields=["currency", "idx"])
            if currency and not any(line.currency == currency for line in lines):
                frappe.get_doc(
                    {
                        "doctype": LINE,
                        "parent": contract.name,
                        "parenttype": CONTRACT,
                        "parentfield": TABLE,
                        "idx": max([0, *[line.idx or 0 for line in lines]]) + 1,
                        "currency": currency,
                        "credit_limit": contract.credit_limit,
                        "control_mode": mode,
                        "control_overdue": 0,
                        "allowed_overdue_days": 0,
                    }
                ).db_insert()
        days = int(contract.payment_term_days or 0)
        if days > 0 and not contract.payment_terms:
            if days not in terms_by_days:
                terms_by_days[days] = terms_for_days(days)
            frappe.db.set_value(CONTRACT, contract.name, "payment_terms", terms_by_days[days], update_modified=False)
