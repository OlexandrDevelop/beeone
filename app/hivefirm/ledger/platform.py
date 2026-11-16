# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Платформні змінні підсистеми «бухоблік» (ledger)."""

POSTED_EDITABLE = ["Ledger Operation"]

DESK: dict[str, list[str]] = {
    "ledger": ["Subconto Kind", "Ledger Account", "Ledger Policy", "Ledger Operation", "Ledger Entry", "Tax Kind",
               "Ledger Account Mapping", "Ledger Period Closing", "Ledger Totals"],
}

ACCOUNTING_TOTALS: dict[str, str] = {"Ledger Entry": "hivefirm.ledger.totals.accounting_totals_mapping"}
