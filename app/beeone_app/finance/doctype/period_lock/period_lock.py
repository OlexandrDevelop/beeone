# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for Period Lock (FIN-001): structure only; the platform reads the records itself."""

from beeone_app.core.catalog import BeeOneCatalog


class PeriodLock(BeeOneCatalog):
    """Edit-ban date per organization with exception roles."""
