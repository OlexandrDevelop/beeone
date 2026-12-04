# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Daily archiving of bank statement lines (GRO-270).

Single source of truth: docs/гроші/рядок-банківської-виписки.md (Відкриті питання: строк зберігання 1095 днів).
Lines are kept 3 years (primary documents, ПКУ п. 44.3), then marked archived; they are never deleted,
so the unique index (bank_account, external_id) still rejects a re-loaded old statement.
"""

import frappe
from frappe.utils import add_days, today

DOCTYPE = "Bank Statement Line"
RETENTION_DAYS = 1095
ARCHIVABLE_STATES = ("posted", "skipped")


def archive_statement_lines():
    """Mark processed (posted/skipped) lines older than RETENTION_DAYS as archived; return the count."""
    border = add_days(today(), -RETENTION_DAYS)
    names = frappe.get_all(
        DOCTYPE,
        filters={"line_state": ["in", list(ARCHIVABLE_STATES)], "operation_date": ["<=", border], "archived": 0},
        pluck="name",
    )
    for name in names:
        frappe.db.set_value(DOCTYPE, name, "archived", 1, update_modified=False)
    frappe.logger("beeone_app.money").info("Архівація рядків виписки: архівовано %s", len(names))
    return len(names)
