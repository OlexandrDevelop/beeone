# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Monthly totals of the register «Ledger Entry»: the column mapping for the platform and the rebuild (BUH-050)."""

import frappe


def accounting_totals_mapping() -> dict:
    """The mapping of the entry columns to the columns of «Ledger Totals» (hook beeone_accounting_totals)."""
    return {
        "chart": "Ledger Account",
        "organization": "organization",
        "amount": "amount",
        "account": {"debit": "account_dr", "credit": "account_cr"},
        "subconto": {
            "debit": ["subconto_dr_1", "subconto_dr_2", "subconto_dr_3"],
            "credit": ["subconto_cr_1", "subconto_cr_2", "subconto_cr_3"],
        },
        # the DocType of a dynamic subconto (a settlement document): documents of different kinds with the same
        # number are separate totals rows and report rows (T-2563)
        "subconto_doctype": {
            "debit": ["subconto_dr_doctype_1", "subconto_dr_doctype_2", "subconto_dr_doctype_3"],
            "credit": ["subconto_cr_doctype_1", "subconto_cr_doctype_2", "subconto_cr_doctype_3"],
        },
        "quantity": {"debit": "qty_dr", "credit": "qty_cr"},
        "currency": {"debit": "currency_dr", "credit": "currency_cr"},
        "currency_amount": {"debit": "currency_amount_dr", "credit": "currency_amount_cr"},
        "totals": {
            "period": "period",
            "organization": "organization",
            "account": "account",
            "subconto": ["subconto_1", "subconto_2", "subconto_3"],
            "subconto_doctype": ["subconto_doctype_1", "subconto_doctype_2", "subconto_doctype_3"],
            "currency": "currency",
            "debit": "debit",
            "credit": "credit",
            "quantity": {"debit": "qty_debit", "credit": "qty_credit"},
            "currency_amount": {"debit": "currency_debit", "credit": "currency_credit"},
        },
    }


def rebuild_totals(organization=None, from_period=None):
    """Rebuild the totals of the register from its entries (all, or one organization and/or from a period)."""
    from frappe.beeone import accounting_totals

    return accounting_totals.rebuild("Ledger Entry", organization, from_period)
