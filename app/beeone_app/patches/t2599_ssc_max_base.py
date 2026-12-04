# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Correct only recognized legacy SSC seed rows, retaining identities and custom history."""

from decimal import Decimal

import frappe


def execute():
    if not frappe.db.exists("Earning Deduction Kind", "ssc"):
        return
    kind = frappe.get_doc("Earning Deduction Kind", "ssc")
    for day, minimum, old, corrected in (
        ("2025-01-01", 8000, 120000, 160000),
        ("2026-01-01", 8647, 129705, 172940),
    ):
        rows = [r for r in kind.rates if str(r.valid_from) == day]
        if not rows:
            continue  # Missing history belongs to add_missing_rates, not this correction.
        row = rows[0]
        values = tuple(Decimal(str(row.get(f) or 0)) for f in ("rate_percent", "min_base", "max_base"))
        recognized = kind.is_predefined and kind.calc_method == "ssc" and kind.tax == "ssc"
        if recognized and len(rows) == 1 and values == (22, minimum, corrected):
            continue
        if recognized and len(rows) == 1 and values == (22, minimum, old):
            # Update in place: do not save/rebuild the parent or recalculate posted documents.
            frappe.db.set_value("Earning Deduction Rate", row.name, "max_base", corrected, update_modified=False)
        else:
            frappe.logger("beeone_app").warning(
                "T-2599: preserved customized/conflicting SSC history for %s; rows=%s",
                day, [r.as_dict() for r in rows],
            )
