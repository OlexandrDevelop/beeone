# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the UOM catalog."""

from hivefirm.core.catalog import HiveFirmCatalog


class UOM(HiveFirmCatalog):
    """Unit of measure catalog (DK 011-96)."""

    def after_insert(self):
        # Frappe retains this flag on the in-memory document; it only applies
        # to the insert operation and must not bypass later saves.
        self.flags.ignore_permissions = False

