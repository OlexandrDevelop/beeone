# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Production Order document (VYR-006): structure and numbering.

Register movements: production_order_movements.py (T-2262). Calculation and state commands are later tasks.
"""

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ЗВ"


class ProductionOrder(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        from beeone_app.manufacturing import operations

        operations.renumber_product_rows(self)
        operations.autofill(self)
        operations.process(self)
        self.planned_cost = float(operations.planned_materials_cost(self) + operations.total(self))

    def before_submit(self):
        from beeone_app.manufacturing.doctype.production_order import production_order_movements as movements

        movements.ensure_movement_registers()
        movements.check_post(self)

    def before_update_after_submit(self):
        from beeone_app.manufacturing.doctype.production_order import production_order_movements as movements

        movements.check_post(self)

    def before_cancel(self):
        from beeone_app.manufacturing.doctype.production_order import production_order_movements as movements

        movements.check_cancel(self)

    def make_movements(self):
        from beeone_app.manufacturing.doctype.production_order import production_order_movements as movements

        return movements.make_movements(self)

    def check_balances(self):
        # the free balance of «Stock» must not go negative by the reserve
        from beeone_app.inventory.balances import check_stock

        check_stock(self, self._collect_movements())
