# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Patch to create predefined Cash Flow Items."""

from beeone_app.money.install import create_cash_flow_items


def execute():
    create_cash_flow_items()
