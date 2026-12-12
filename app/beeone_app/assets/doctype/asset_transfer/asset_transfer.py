# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Asset Transfer document, «Переміщення майна» (MAI-007): structure, numbering, rights.

Header and row behavior and the checks are not implemented here; the movements are in beeone_app/assets/asset_movements.py.
"""

from beeone_app.assets import asset_movements as movements
from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DOCTYPE = "Asset Transfer"
DEFAULT_PREFIX = "ПМН"


def ensure_movement_registers():
    movements.ensure_movement_registers(DOCTYPE)


def on_doctype_update():
    ensure_movement_registers()


class AssetTransfer(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        movements.check_transfer_changes(self)

    def before_submit(self):
        ensure_movement_registers()

    def before_cancel(self):
        movements.check_no_later_documents(self)

    def make_movements(self):
        return movements.transfer_movements(self)

    def _post_movements(self):
        super()._post_movements()
        movements.write_transfer_params(self)

    def _unpost_movements(self):
        super()._unpost_movements()
        movements.remove_transfer_params(self)
