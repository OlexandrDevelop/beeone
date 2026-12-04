# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Debt Adjustment document (VZR-006): structure, numbering, totals and movements (T-2259).

Movements: debt_adjustment_movements.py (docs/взаєморозрахунки/коригування-боргу.md).
"""

from frappe.utils import formatdate

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "КБ"


class DebtAdjustment(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def get_title(self):
        return f"Коригування боргу {self.name} від {formatdate(self.posting_date, 'dd.mm.yyyy')}"

    def validate(self):
        from beeone_app.settlements.doctype.debt_adjustment.debt_adjustment_movements import recalculate

        recalculate(self)

    def make_movements(self):
        from beeone_app.settlements.doctype.debt_adjustment.debt_adjustment_movements import make_movements

        return make_movements(self)

    def before_submit(self):
        from beeone_app.settlements.doctype.debt_adjustment.debt_adjustment_movements import check_row_balances

        check_row_balances(self)
