# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Counterparty pick form and quick search (KNT-050).

Source of truth: docs/контрагенти/контрагенти.md, "Форми" and "Подання в посиланнях".
"""

import frappe

from beeone_app.counterparties import contact_info_search

# The soft filter of the pick form: the document's purpose -> the flag of the counterparty.
PURPOSE_FLAGS = {
    "sales": "is_customer",
    "purchases": "is_supplier",
    "consignor": "is_consignor",
    "commission_agent": "is_commission_agent",
}


def _text_matches(text):
    """Names of counterparties found by the quick search; None when the text is empty."""
    text = (text or "").strip()
    if not text:
        return None
    like = f"%{text}%"
    names = set(
        frappe.db.sql_list(
            """
            SELECT name FROM `tabCounterparty`
            WHERE counterparty_name LIKE %s OR full_name LIKE %s OR code LIKE %s
               OR edrpou LIKE %s OR itn LIKE %s
            """,
            (like, like, like, like, like),
        )
    )
    found = contact_info_search.find_by_phone(text, "counterparty") + contact_info_search.find_by_email(
        text, "counterparty"
    )
    names.update(owner for _owner_type, owner in found)
    return names


@frappe.whitelist()
def pick_counterparties(text=None, purpose=None, all_counterparties=False, limit=20):
    """Items (not groups) without the deletion mark for a pick form.

    `purpose` sets the soft filter by flag; `all_counterparties` (the button "Усі контрагенти")
    removes it. Visibility follows the user's access groups.
    """
    from beeone_app.counterparties.access import visible_counterparties_condition

    names = _text_matches(text)
    if names is not None and not names:
        return []
    conditions = ["IFNULL(is_group, 0) = 0", "IFNULL(deletion_mark, 0) = 0"]
    params = []
    flag = PURPOSE_FLAGS.get(purpose)
    if flag and not frappe.parse_json(all_counterparties):
        conditions.append(f"IFNULL({flag}, 0) = 1")
    if names is not None:
        conditions.append("name IN (" + ", ".join(["%s"] * len(names)) + ")")
        params.extend(sorted(names))
    visible = visible_counterparties_condition()
    if visible:
        conditions.append(visible)
    limit = int(limit or 20)
    return frappe.db.sql(
        f"""
        SELECT name, counterparty_name, edrpou, main_phone
        FROM `tabCounterparty`
        WHERE {" AND ".join(conditions)}
        ORDER BY counterparty_name ASC
        LIMIT {limit}
        """,  # noqa: S608
        params,
        as_dict=True,
    )
