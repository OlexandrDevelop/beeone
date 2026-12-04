# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Asset Disposal document, «Списання майна» (MAI-008): structure, numbering, rights.

Header and row behavior and the checks are not implemented here; the movements are in beeone_app/assets/asset_movements.py.
"""

from beeone_app.assets import asset_movements as movements
from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DOCTYPE = "Asset Disposal"
DEFAULT_PREFIX = "СМ"


def ensure_movement_registers():
    movements.ensure_movement_registers(DOCTYPE)


def on_doctype_update():
    ensure_movement_registers()


class AssetDisposal(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_submit(self):
        ensure_movement_registers()

    def make_movements(self):
        return movements.disposal_movements(self)

    def _post_movements(self):
        super()._post_movements()
        movements.set_state(self, "disposed")

    def _unpost_movements(self):
        super()._unpost_movements()
        movements.set_state(self, "in_use")
