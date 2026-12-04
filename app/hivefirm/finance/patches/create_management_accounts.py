# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Patch: the predefined accounts of the management chart (FIN-013)."""

from hivefirm.finance.data.management_accounts import ensure_management_accounts


def execute():
    ensure_management_accounts()
