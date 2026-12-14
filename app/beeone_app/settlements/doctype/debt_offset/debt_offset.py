# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Debt Offset document (VZR-004): structure, numbering, registry of parts.

Behaviour, checks and movements are added by later tasks in the files
`debt_offset_*_checks.py` and `debt_offset_*_movements.py` of this folder.
"""

import importlib
import pkgutil
from pathlib import Path

import frappe
from frappe import _
from frappe.utils import formatdate

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.forms import recalculate_totals
from beeone_app.core.numbering import name_for
from beeone_app.settlements.doctype.debt_offset.debt_offset_amounts import recalc_amounts
from beeone_app.settlements.doctype.debt_offset.debt_offset_registry import (
    collect_movements,
    run_post_checks,
    run_save_checks,
)

DEFAULT_PREFIX = "ВЗ"


def _import_parts() -> None:
    """Import every debt_offset_*_checks.py and debt_offset_*_movements.py of the folder."""
    for module in pkgutil.iter_modules([str(Path(__file__).parent)]):
        if module.name.startswith("debt_offset_") and module.name.endswith(("_checks", "_movements")):
            importlib.import_module(f"{__package__}.{module.name}")


_import_parts()


class DebtOffset(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def get_title(self):
        return f"Взаємозалік {self.name} від {formatdate(self.posting_date, 'dd.mm.yyyy')}"

    def validate(self):
        # `mandatory_depends_on` is only a form rule: the server enforces it here
        if self.operation_kind != "debt_transfer" and not self.counterparty:
            frappe.throw(_("Counterparty is required"), frappe.MandatoryError)
        if self.operation_kind == "inter_organization":
            for fieldname in ("second_organization", "second_counterparty"):
                if not self.get(fieldname):
                    frappe.throw(_("{0} is required").format(self.meta.get_label(fieldname)), frappe.MandatoryError)
        recalc_amounts(self)
        recalculate_totals(self)
        run_save_checks(self)

    def before_submit(self):
        run_post_checks(self)

    def make_movements(self):
        result = collect_movements(self)
        # УП-ВЗЛ-1…6: the amounts are those of the settlement movements (in each organization of the document)
        from beeone_app.finance.management_postings import debt_offset_entries, debt_offset_income_expense

        result["Management Entry"] = debt_offset_entries(self, result)
        # the difference between the sides (УП-ВЗЛ-1/6, А1) of a foreign-currency document is the exchange difference, a one-sided one posts via 00 (T-2864)
        result["Income Expense"] = debt_offset_income_expense(self, result["Management Entry"])
        return result
