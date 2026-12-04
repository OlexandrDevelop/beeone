# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Bank Exchange Format: catalog of the bank exchange formats with their limits (GRO-009). Changed by data, without code."""

from beeone_app.core.catalog import BeeOneCatalog


class BankExchangeFormat(BeeOneCatalog):
    def autoname(self):
        self.name = self.code
