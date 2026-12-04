# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Patch: the accounts 60 «Доходи» and 70 «Витрати» made by the 1С migration had no subconto (item, business line,
department), so the depreciation and the month closing could not write their entries; the predefined subconto are set."""

from beeone_app.finance.data.management_accounts import ensure_management_accounts


def execute():
    ensure_management_accounts()
