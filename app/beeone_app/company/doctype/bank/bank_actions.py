# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KOM-041: command «Створити контрагента банку» (docs/компанія/банки.md, поле «Контрагент банку»)."""

import frappe
from frappe import _

DOCTYPE = "Bank"
KIND_LEGAL_ENTITY = "legal_entity"


@frappe.whitelist()
def create_counterparty(bank) -> str:
    """Creates the bank's counterparty (legal entity, supplier), stores it in Bank.counterparty, returns its name."""
    doc = frappe.get_doc(DOCTYPE, bank)
    doc.check_permission("write")
    if doc.get("counterparty"):
        frappe.throw(_("Контрагента банку вже створено"))
    edrpou = (doc.get("edrpou") or "").strip()
    if not edrpou:
        frappe.throw(_("Заповніть код ЄДРПОУ банку"))
    counterparty = frappe.get_doc(
        {
            "doctype": "Counterparty",
            "counterparty_name": doc.title,
            "counterparty_kind": KIND_LEGAL_ENTITY,
            "edrpou": edrpou,
            "is_supplier": 1,
        }
    ).insert()
    # counterparty is free for classifier banks: set it directly, bypassing the read-only guard on save
    frappe.db.set_value(DOCTYPE, doc.name, "counterparty", counterparty.name)
    return counterparty.name
