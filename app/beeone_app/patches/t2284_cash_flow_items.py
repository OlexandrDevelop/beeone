# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Predefined financing Cash Flow Items for existing sites (T-2284, GRO-358).
Source of truth: docs/гроші/статті-руху-грошових-коштів.md.

Creates the missing items "Внески власників", "Виплата дивідендів", "Отримання / повернення позик",
"Лізингові платежі" and "Сплата відсотків". An item is looked up by `predefined_id`, so existing items are never
overwritten or duplicated; a user-made root item with the same title and no `predefined_id` is adopted (only its
`predefined_id` is set) because the title is unique within the parent. A repeated run changes nothing.
"""

import frappe

from beeone_app.money.data.cash_flow_items import PREDEFINED, PREDEFINED_T2284
from beeone_app.money.install import create_cash_flow_items


def _adopt_existing():
    titles = {row[0]: row[1] for row in PREDEFINED}
    for predefined_id in PREDEFINED_T2284:
        if frappe.db.exists("Cash Flow Item", {"predefined_id": predefined_id}):
            continue
        name = frappe.db.get_value(
            "Cash Flow Item",
            {"title": titles[predefined_id], "is_group": 0, "predefined_id": ["in", ["", None]]},
        )
        if name:
            frappe.db.set_value("Cash Flow Item", name, "predefined_id", predefined_id, update_modified=False)


def execute():
    if not frappe.db.table_exists("Cash Flow Item"):
        return
    _adopt_existing()
    create_cash_flow_items()  # creates only the predefined ids that are missing
