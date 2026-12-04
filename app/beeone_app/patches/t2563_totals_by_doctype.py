# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2563: the totals of «Ledger Entry» keep the DocType of a dynamic subconto — rebuilt once from the entries."""


def execute():
    from beeone_app.ledger.totals import rebuild_totals

    rebuild_totals()
