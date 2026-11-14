# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the VAT Rate catalog."""

from hivefirm.core.catalog import HiveFirmCatalog


class VATRate(HiveFirmCatalog):
    """DocType VAT Rate — довідник ставок ПДВ."""

    def after_insert(self):
        self.flags.ignore_permissions = False
