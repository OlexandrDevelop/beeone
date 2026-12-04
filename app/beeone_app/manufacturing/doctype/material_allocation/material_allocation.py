# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Material Allocation document (VYR-009): structure and numbering.

Register movements: material_allocation_movements.py (T-2262). Calculation and filling are later tasks.
"""

import frappe

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "РЗ"


class MaterialAllocation(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def before_submit(self):
        from beeone_app.manufacturing.doctype.material_allocation import material_allocation_movements as movements

        movements.ensure_movement_registers()
        movements.check_post(self)

    def before_update_after_submit(self):
        from beeone_app.manufacturing.doctype.material_allocation import material_allocation_movements as movements

        movements.check_post(self)

    def make_movements(self):
        from beeone_app.manufacturing.doctype.material_allocation import material_allocation_movements as movements

        return movements.make_movements(self)
