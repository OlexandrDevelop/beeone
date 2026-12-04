# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Predefined accounts of the new accounting areas for existing sites (T-2284, BUH-256).
Source of truth: docs/бухоблік/план-рахунків.md.

Creates the missing accounts 284, 41/411/412, 47/471/473/474, 505, 506, 53/531, 67/671/672, 684 and 975. The class
installers skip a code that already exists, so an account the user changed (name, flags, subconto) is never
overwritten and a repeated run changes nothing.
"""

from beeone_app.ledger.install import install_accounts_class56


def execute():
    install_accounts_class56()
