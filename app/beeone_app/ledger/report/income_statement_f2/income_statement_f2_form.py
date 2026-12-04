# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-160: parameter behaviour of the «Income Statement F2» (Ф2 «Фінансові результати»).

Source of truth: docs/бухоблік/звіт-ф2-фінансові-результати.md, "Поведінка параметрів" (as in F1).
"""

import json

import frappe

from beeone_app.ledger.policy import policy_on, policy_visible


def _filters(filters):
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    return dict(filters or {})


@frappe.whitelist()
def on_filter_change(filters=None, name=None):
    """Filters after the user changed ``name``.

    A change of the organization or of the report date takes ``statement_form``
    from the ledger policy of the organization on the report date.
    """
    filters = _filters(filters)
    if (
        name in ("organization", "report_date")
        and filters.get("organization")
        and filters.get("report_date")
        and policy_visible(filters["organization"])
    ):
        policy = policy_on(filters["organization"], filters["report_date"]) or {}
        if policy.get("statement_form"):
            filters["statement_form"] = policy["statement_form"]
    return filters
