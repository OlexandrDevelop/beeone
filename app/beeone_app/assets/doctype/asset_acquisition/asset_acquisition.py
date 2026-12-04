# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Asset Acquisition document, «Прийняття до обліку майна» (MAI-005): structure, numbering, rights.

Header and row behavior and the checks are not implemented here; the movements are in beeone_app/assets/asset_movements.py.
"""

from beeone_app.assets import asset_movements as movements
from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DOCTYPE = "Asset Acquisition"
DEFAULT_PREFIX = "ПМ"


def ensure_movement_registers():
    movements.ensure_movement_registers(DOCTYPE)


def on_doctype_update():
    ensure_movement_registers()


class AssetAcquisition(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        movements.check_acquisition_rows(self)

    def before_submit(self):
        ensure_movement_registers()
        movements.check_not_accepted(self)

    def check_balances(self):
        movements.check_acquisition_stock(self, self._collect_movements())

    def before_cancel(self):
        movements.check_no_dependent_documents(self)

    def make_movements(self):
        return movements.acquisition_movements(self)

    def _post_movements(self):
        super()._post_movements()
        movements.write_params(self)
        movements.set_state(self, "in_use")

    def _unpost_movements(self):
        super()._unpost_movements()
        movements.remove_all_params(self)
        movements.set_state(self, "not_accepted")
