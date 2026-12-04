"""Dossier section «Контактні особи» (KNT-056): main person first, then by name; marked ones are hidden."""

import frappe

from beeone_app.counterparties import dossier, enums
from beeone_app.counterparties.dossier_sections._common import column

SECTION_ID = "contacts"


def build(filters):
    persons = frappe.get_all(
        "Contact Person",
        filters={"counterparty": filters.get("counterparty"), "deletion_mark": 0},
        fields=["name", "contact_name", "position", "contact_role", "main_phone", "main_email", "is_main"],
        order_by="contact_name asc",
    )
    persons.sort(key=lambda row: not row.is_main)
    rows = [
        {
            "ct_name": person.name,
            "ct_name_title": person.contact_name,
            "ct_position": person.position,
            "ct_role": enums.label("contact_role", person.contact_role) if person.contact_role else "",
            "ct_phone": person.main_phone,
            "ct_email": person.main_email,
            "ct_is_main": bool(person.is_main),
        }
        for person in persons
    ]
    return {
        "id": SECTION_ID,
        "title": dossier.SECTION_TITLES[SECTION_ID],
        "columns": [
            column("ct_name", "ПІБ", "Link"),
            column("ct_position", "Посада"),
            column("ct_role", "Роль"),
            column("ct_phone", "Телефон"),
            column("ct_email", "E-mail"),
            column("ct_is_main", "Основна", "Check"),
        ],
        "rows": rows,
    }


dossier.SECTION_BUILDERS[SECTION_ID] = build
