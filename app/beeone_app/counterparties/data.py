# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Predefined counterparty «Роздрібний покупець» (KNT-007).

Source of truth: docs/контрагенти/контрагенти.md, "Структура › Предвизначені елементи".
"""

import frappe

RETAIL_CUSTOMER_ID = "retail_customer"
RETAIL_CUSTOMER_NAME = "Роздрібний покупець"


def ensure_predefined() -> None:
    """Create the predefined counterparties that are missing; repeatable, never duplicates.

    The element is identified only by `predefined_id`, so a renamed record is not recreated.
    """
    from beeone_app.counterparties.platform import ensure_counterparty_catalog

    ensure_counterparty_catalog()
    if frappe.db.exists("Counterparty", {"predefined_id": RETAIL_CUSTOMER_ID}):
        return
    frappe.get_doc(
        {
            "doctype": "Counterparty",
            "counterparty_name": RETAIL_CUSTOMER_NAME,
            "counterparty_kind": "individual",
            "is_customer": 1,
            "is_group": 0,
            "predefined_id": RETAIL_CUSTOMER_ID,
        }
    ).insert(ignore_permissions=True)


def retail_customer() -> str:
    """Return `name` of the predefined «Роздрібний покупець», even after it was renamed."""
    name = frappe.db.get_value("Counterparty", {"predefined_id": RETAIL_CUSTOMER_ID}, "name")
    if not name:
        ensure_predefined()
        name = frappe.db.get_value("Counterparty", {"predefined_id": RETAIL_CUSTOMER_ID}, "name")
    if not name:
        raise RuntimeError("Missing predefined Counterparty retail_customer")
    return str(name)
