# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Customer Return document (PRD-010): structure, numbering, registry of parts.

Behaviour, checks and movements are added by later tasks in the files
`customer_return_*_checks.py` and `customer_return_*_movements.py` of this folder.
"""

import importlib
import pkgutil
from pathlib import Path

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.forms import recalculate_totals
from beeone_app.core.numbering import name_for
from beeone_app.sales.doctype.customer_return.customer_return_registry import (
    collect_movements,
    run_post_checks,
    run_save_checks,
)

DEFAULT_PREFIX = "ПВ"


def _import_parts() -> None:
    """Import every customer_return_*_checks.py and customer_return_*_movements.py of the folder."""
    for module in pkgutil.iter_modules([str(Path(__file__).parent)]):
        if module.name.startswith("customer_return_") and module.name.endswith(("_checks", "_movements")):
            importlib.import_module(f"{__package__}.{module.name}")


_import_parts()


class CustomerReturn(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        recalculate_totals(self)
        run_save_checks(self)

    def before_submit(self):
        run_post_checks(self)

    def make_movements(self):
        from beeone_app.finance.management_documents import with_management

        return with_management(self, collect_movements(self))

