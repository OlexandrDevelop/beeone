# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Asset Disposal document, «Списання майна» (MAI-008): structure, numbering, rights.

T-2816: the rows are calculated from the register «Майно» on the date of the document and checked on saving and posting
(docs/майно/списання-майна.md); the movements and the checks are in beeone_app/assets/asset_movements.py, the accounting
entries СМ-1…СМ-7 in beeone_app/ledger/postings/assets.py.
"""

from beeone_app.assets import asset_movements as movements
from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DOCTYPE = "Asset Disposal"
DEFAULT_PREFIX = "СМ"


def ensure_movement_registers():
    movements.ensure_movement_registers(DOCTYPE)


def on_doctype_update():
    ensure_movement_registers()


class AssetDisposal(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        if self.get("operation_kind") != "shortage":
            self.culprit = None
        if not self.get("culprit"):
            self.compensation_amount = 0
        movements.fill_disposal_rows(self)
        movements.check_disposal_rows(self)

    def before_submit(self):
        ensure_movement_registers()
        movements.check_disposal_on_post(self)

    def before_update_after_submit(self):
        """Editing a posted document in place (П17) is a repost: the rows are calculated and checked again."""
        movements.fill_disposal_rows(self)
        movements.check_disposal_rows(self)
        movements.check_disposal_on_post(self)

    def make_movements(self):
        return movements.disposal_movements(self)

    def _post_movements(self):
        super()._post_movements()
        movements.set_state(self, "disposed")

    def _unpost_movements(self):
        super()._unpost_movements()
        movements.set_state(self, "in_use")
