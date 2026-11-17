# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Sales Shipment document (PRD-008): structure, numbering, registry of parts.

Behaviour, checks and movements are added by later tasks in the files
`sales_shipment_*_checks.py` and `sales_shipment_*_movements.py` of this folder.
"""

import importlib
import pkgutil
from pathlib import Path

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.forms import recalculate_totals
from hivefirm.core.numbering import name_for
from hivefirm.sales.doctype.sales_shipment.sales_shipment_post_checks import check_unpost
from hivefirm.sales.doctype.sales_shipment.sales_shipment_registry import (
    collect_movements,
    run_post_checks,
    run_save_checks,
)

DEFAULT_PREFIX = "ВН"


def _import_parts() -> None:
    """Import every sales_shipment_*_checks.py and sales_shipment_*_movements.py of the folder."""
    for module in pkgutil.iter_modules([str(Path(__file__).parent)]):
        if module.name.startswith("sales_shipment_") and module.name.endswith(("_checks", "_movements")):
            importlib.import_module(f"{__package__}.{module.name}")


_import_parts()


class SalesShipment(HiveFirmDocument):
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

    def before_cancel(self):
        check_unpost(self)

    def make_movements(self):
        return collect_movements(self)
