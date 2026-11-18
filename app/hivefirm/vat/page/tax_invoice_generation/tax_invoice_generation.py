# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

import frappe

ALLOWED_ROLES = {"Administrator", "Адміністратор", "Бухгалтер", "Керівник податкового обліку"}

# Parameters and the "events" table of docs/пдв/формування-пн.md.
PARAMETERS = [
    {"fieldname": "organization", "label": "Організація", "required": True},
    {"fieldname": "date_from", "label": "Період з", "required": True},
    {"fieldname": "date_to", "label": "Період по", "required": True},
    {"fieldname": "counterparty", "label": "Контрагент", "required": False},
    {"fieldname": "mode", "label": "Режим", "required": True,
     "options": ["Окремі ПН", "Зведені за місяць"], "default": "Окремі ПН"},
    {"fieldname": "after", "label": "Дії після створення", "required": True,
     "options": ["Лише створити", "Створити і провести", "Створити, провести, підписати", "…і надіслати"],
     "default": "Створити і провести"},
]

EVENT_COLUMNS = [
    {"fieldname": "selected", "label": "Створити"},
    {"fieldname": "event_document", "label": "Документ першої події"},
    {"fieldname": "event_date", "label": "Дата події"},
    {"fieldname": "counterparty", "label": "Контрагент"},
    {"fieldname": "contract", "label": "Договір"},
    {"fieldname": "event_kind", "label": "Вид події"},
    {"fieldname": "base", "label": "База"},
    {"fieldname": "vat_amount", "label": "ПДВ"},
    {"fieldname": "no_invoice_reason", "label": "Тип причини"},
    {"fieldname": "register_deadline", "label": "Граничний строк"},
    {"fieldname": "note", "label": "Примітка"},
]


@frappe.whitelist()
def get_layout() -> dict:
    """Return the static structure of the page; reads and writes nothing.

    Filling the events from the VAT First Event register and the batch creation
    of draft Tax Invoice documents are implemented by later tasks.
    """
    if frappe.session.user != "Administrator" and not ALLOWED_ROLES.intersection(frappe.get_roles()):
        frappe.throw("Недостатньо прав для відкриття сторінки", frappe.PermissionError)
    return {
        "parameters": [dict(p) for p in PARAMETERS],
        "columns": [dict(c) for c in EVENT_COLUMNS],
    }
