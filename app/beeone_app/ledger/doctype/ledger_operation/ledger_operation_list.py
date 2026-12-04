# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-108: Ledger Operation list (docs/бухоблік/операція-бухгалтерська.md, «Форми»)."""

import frappe

DOCTYPE = "Ledger Operation"
LIST_COLUMNS = ["posting_date", "name", "organization", "operation_content", "document_amount", "responsible"]


@frappe.whitelist()
def list_filters(organization=None, date_from=None, date_to=None, responsible=None):
    """Filters of the list: organization, period (inclusive), responsible; empty values are skipped."""
    filters = []
    if organization:
        filters.append([DOCTYPE, "organization", "=", organization])
    if date_from:
        filters.append([DOCTYPE, "posting_date", ">=", date_from])
    if date_to:
        filters.append([DOCTYPE, "posting_date", "<=", date_to])
    if responsible:
        filters.append([DOCTYPE, "responsible", "=", responsible])
    return filters


@frappe.whitelist()
def list_columns():
    return LIST_COLUMNS
