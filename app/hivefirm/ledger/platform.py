# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Платформні змінні підсистеми «бухоблік» (ledger)."""

POSTED_EDITABLE = ["Ledger Operation"]

DESK: dict[str, list[str]] = {
    "ledger": ["Subconto Kind", "Ledger Account", "Ledger Policy", "Ledger Operation", "Ledger Entry", "Tax Kind",
               "Ledger Account Mapping", "Ledger Period Closing"],
}
