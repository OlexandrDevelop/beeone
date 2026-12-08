# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Customer Order document (PRD-006): structure, numbering, registry of parts.

Behaviour, checks and movements are added by later tasks in the files
`customer_order_*_checks.py` and `customer_order_*_movements.py` of this folder.
"""

import importlib
import pkgutil
from pathlib import Path

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.forms import recalculate_totals
from beeone_app.core.numbering import name_for
from beeone_app.sales.doctype.customer_order.customer_order_registry import (
    collect_movements,
    run_post_checks,
    run_save_checks,
)

DEFAULT_PREFIX = "ТД"


def _import_parts() -> None:
    """Import every customer_order_*_checks.py and customer_order_*_movements.py of the folder."""
    for module in pkgutil.iter_modules([str(Path(__file__).parent)]):
        if module.name.startswith("customer_order_") and module.name.endswith(("_checks", "_movements")):
            importlib.import_module(f"{__package__}.{module.name}")


_import_parts()

from beeone_app.sales.doctype.customer_order.customer_order_post_checks import (  # noqa: E402
    check_period,
    check_required_columns,
)
from beeone_app.sales.doctype.customer_order.customer_order_orders_movements import warn_if_shipped  # noqa: E402
from beeone_app.sales.doctype.customer_order.customer_order_status import check_state, fill_state  # noqa: E402


@frappe.whitelist()
def reservation_enabled() -> int:
    """The column «Резерв» of the table «Запаси» is shown while «Резервування запасів» is on (docs/продажі/замовлення-покупця.md:539)."""
    from beeone_app.company.settings import is_enabled

    return 1 if is_enabled("use_reservation") else 0


class CustomerOrder(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def before_validate(self):
        fill_state(self)
        check_required_columns(self)

    def before_cancel(self):
        check_period(self)
        warn_if_shipped(self)

    def validate(self):
        check_state(self)
        recalculate_totals(self)
        run_save_checks(self)

    def before_submit(self):
        run_post_checks(self)

    def make_movements(self):
        return collect_movements(self)

    def check_balances(self):
        # free balance of the register «Stock» must not go negative by the reserve
        from beeone_app.inventory.balances import check_stock

        check_stock(self, self._collect_movements())
