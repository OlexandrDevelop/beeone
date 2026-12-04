# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Patch to create the initial Bank Exchange Formats."""

from beeone_app.money.data.bank_exchange_formats import create_bank_exchange_formats


def execute():
    create_bank_exchange_formats()
