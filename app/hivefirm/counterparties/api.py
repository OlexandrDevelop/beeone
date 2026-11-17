# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
API списків контрагентів: групи доступу (KNT-005).
"""

import frappe


@frappe.whitelist()
def access_group_list_data():
    """Рядки списку груп доступу: найменування, коментар, кількість контрагентів.

    Кількість — контрагенти-елементи (не групи) без позначки на видалення.
    Сортування за найменуванням.
    """
    groups = frappe.get_all(
        "Counterparty Access Group",
        fields=["name", "access_group_name", "comment"],
        order_by="access_group_name asc",
    )
    counts = {
        row.access_group: row.cnt
        for row in frappe.db.sql(
            """
            SELECT access_group, COUNT(*) AS cnt
            FROM `tabCounterparty`
            WHERE IFNULL(access_group, '') != ''
              AND IFNULL(is_group, 0) = 0
              AND IFNULL(deletion_mark, 0) = 0
            GROUP BY access_group
            """,
            as_dict=True,
        )
    }
    return [
        {
            "name": g.name,
            "access_group_name": g.access_group_name,
            "comment": g.comment,
            "counterparties_count": counts.get(g.name, 0),
        }
        for g in sorted(groups, key=lambda g: g.access_group_name or "")
    ]


@frappe.whitelist()
def counterparties_of_group(access_group):
    """Відбір списку контрагентів для команди «Контрагенти групи»."""
    return {"access_group": access_group}
