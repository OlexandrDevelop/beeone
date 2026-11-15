# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Month Closing document (FIN-002): structure only."""

from hivefirm.core.document import HiveFirmDocument


class MonthClosing(HiveFirmDocument):
    """Month closing: header, steps and issues tables. Step logic belongs to later tasks."""
