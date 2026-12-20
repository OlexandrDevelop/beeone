# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Debt Adjustment document (VZR-006): structure, numbering, totals and movements (T-2259).

Movements: debt_adjustment_movements.py (docs/взаєморозрахунки/коригування-боргу.md).
"""

from frappe.utils import formatdate

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "КБ"


class DebtAdjustment(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def get_title(self):
        return f"Коригування боргу {self.name} від {formatdate(self.posting_date, 'dd.mm.yyyy')}"

    def validate(self):
        from beeone_app.settlements.doctype.debt_adjustment.debt_adjustment_movements import recalculate

        recalculate(self)

    def make_movements(self):
        from beeone_app.settlements.doctype.debt_adjustment.debt_adjustment_movements import make_movements

        result = make_movements(self)
        # УП-КБ-1…4: the amounts are those of the settlement movements
        from beeone_app.finance.management_postings import debt_adjustment_entries

        result["Management Entry"] = debt_adjustment_entries(self, result)
        return result

    def before_submit(self):
        from beeone_app.settlements.doctype.debt_adjustment.debt_adjustment_movements import apply_book_values, check_row_balances

        check_row_balances(self)
        apply_book_values(self)
