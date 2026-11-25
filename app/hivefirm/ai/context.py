# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""What the AI assistant should know about the user's situation (hook beeone_ai_context)."""

import frappe


def context(_context):
    from hivefirm.ledger.report.ledger_account_trial_balance.ledger_account_trial_balance import _main_organization

    organization = _main_organization()
    if not organization:
        return None
    title = frappe.db.get_value("Organization", organization, "title") or organization
    return f"The user's main organization: «{title}» (Organization {organization}); use it when the question names none."
