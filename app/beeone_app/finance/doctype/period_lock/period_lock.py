# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for Period Lock (FIN-001): structure only; the platform reads the records itself."""

from beeone_app.core.catalog import HiveFirmCatalog


class PeriodLock(HiveFirmCatalog):
    """Edit-ban date per organization with exception roles."""
