# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Predefined business lines and helper functions."""

import frappe

PREDEFINED = [
    ("main_activity", "Основна діяльність", 0),
    ("overhead", "Загальногосподарські витрати", 1),
]


def get_predefined(predefined_id: str) -> str | None:
    """Return the name (PK) of the Business Line record for the given predefined_id."""
    return frappe.db.get_value("Business Line", {"predefined_id": predefined_id})
