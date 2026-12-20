# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Debt Adjustment document (VZR-006): structure, numbering, totals and movements (T-2259).

Movements: debt_adjustment_movements.py (docs/взаєморозрахунки/коригування-боргу.md).
"""

import frappe
from frappe import _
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
        self.check_write_off_rows()

    def check_write_off_rows(self):
        """Write-offs are for a debt only: an advance is not a bad debt / a written-off payable (docs «Тип розрахунків»,
        Інструкція № 291: 944 / 717 are not the accounts of 681 / 371; T-3024)."""
        if self.operation_kind not in ("write_off_receivable", "write_off_payable"):
            return
        for no, row in enumerate(self.get("debts") or [], start=1):
            if (row.get("settlement_type") or "debt") == "advance":
                frappe.throw(_("Рядок {0}: списання можливе лише для боргу, аванс можна змінити тільки ручним коригуванням").format(row.get("idx") or no))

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
