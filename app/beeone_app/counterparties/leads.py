# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Counterparty and contact person created from a lead (KNT-051).

Source of truth: docs/контрагенти/контрагенти.md ("при введенні на підставі", Відкриті питання),
docs/контрагенти/контактні-особи.md ("при введенні на підставі"), crm/ліди.md А2.
"""

import frappe

from beeone_app.counterparties import contact_info

NAME_LENGTH = 100
FULL_NAME_LENGTH = 250


def _lead(lead):
    if isinstance(lead, str):
        return frappe.get_doc("Lead", lead)
    return lead


def _get(lead, field):
    value = lead.get(field)
    return value if value not in (None, "") else None


def counterparty_from_lead(lead) -> dict:
    """Draft of the counterparty for a lead; nothing is written."""
    lead = _lead(lead)
    name = lead.get("lead_name") or ""
    is_company = bool(lead.get("is_company"))
    return {
        "doctype": "Counterparty",
        "counterparty_name": name[:NAME_LENGTH],
        "full_name": name[:FULL_NAME_LENGTH],
        # a sole proprietor lead is corrected by the user by hand (no such sign on the lead)
        "counterparty_kind": "legal_entity" if is_company else "individual",
        "is_customer": 1,
        "is_supplier": 0,
        "is_other_party": 0,
        "is_consignor": 0,
        "is_commission_agent": 0,
        "responsible": _get(lead, "responsible"),
        "lead_source": _get(lead, "source"),
        "comment": _get(lead, "comment"),
        "code": None,
        "edrpou": None,
        "itn": None,
        "branch_code": None,
        "access_group": None,
        "parent_counterparty": None,
    }


def contact_person_from_lead(lead, counterparty) -> dict:
    """Draft of the main contact person of the created counterparty; nothing is written."""
    lead = _lead(lead)
    is_company = bool(lead.get("is_company"))
    return {
        "doctype": "Contact Person",
        "contact_name": lead.get("contact_name") if is_company else lead.get("lead_name"),
        "position": _get(lead, "position"),
        "comment": _get(lead, "comment"),
        "is_main": 1,
        "counterparty": counterparty,
    }


def create_from_lead(lead) -> dict:
    """Create the counterparty and the main contact person, copy the contact info of the lead.

    All or nothing: an error at any step rolls everything back.
    """
    lead = _lead(lead)
    savepoint = "counterparty_from_lead"
    frappe.db.savepoint(savepoint)
    try:
        counterparty = frappe.get_doc(counterparty_from_lead(lead)).insert()
        person = frappe.get_doc(contact_person_from_lead(lead, counterparty.name)).insert()

        rows = contact_info.get_contact_info("lead", lead.name)
        if rows:
            contact_info.set_contact_info("counterparty", counterparty.name, rows)
            person_rows = []
            for type_ in ("phone", "email"):
                first = next((r for r in rows if r.get("type") == type_), None)
                if first:
                    person_rows.append(first)
            if person_rows:
                contact_info.set_contact_info("contact_person", person.name, person_rows)
    except Exception:
        frappe.db.rollback(save_point=savepoint)
        raise
    return {"counterparty": counterparty.name, "contact_person": person.name}
