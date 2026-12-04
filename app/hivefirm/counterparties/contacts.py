# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contact person helpers: main person flag and the default person (KNT-032).

Source of truth: docs/контрагенти/контактні-особи.md ("Основна", algorithm А1).
"""

import frappe

DOCTYPE = "Contact Person"


def default_is_main(counterparty, exclude=None) -> bool:
    """True when the counterparty has no other contact persons without a deletion mark."""
    if not counterparty:
        return False
    filters = {"counterparty": counterparty, "deletion_mark": 0}
    if exclude:
        filters["name"] = ("!=", exclude)
    return not frappe.db.exists(DOCTYPE, filters)


def default_contact_person(counterparty) -> str | None:
    """А1: the main person among unmarked ones; else the only person; else None."""
    if not counterparty:
        return None
    persons = frappe.get_all(
        DOCTYPE,
        filters={"counterparty": counterparty, "deletion_mark": 0},
        fields=["name", "is_main"],
        order_by="creation asc, name asc",
        limit_page_length=0,
    )
    for person in persons:
        if person.is_main:
            return person.name
    return persons[0].name if len(persons) == 1 else None
