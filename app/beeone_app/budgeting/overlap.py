# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Control of overlapping plans in the register «Budget Register» (BUD-008).

Single source of truth: docs/бюджетування/регістр-бюджети.md, section «Контроль».
"""

import frappe
from frappe import _
from frappe.utils import formatdate, getdate

REGISTER = "Budget Register"
# the item is not part of the overlap key: the overlap is decided by the dimensions without it
KEY_DIMENSIONS = ("organization", "scenario", "budget_kind", "plan_period", "department", "business_line")


def check_overlap(budget):
    """Throw if a line of `budget` plans a key already held by another budget in the register.

    Rows of the budget itself (re-posting) are not an overlap. Negative balances are not controlled.
    """
    seen = set()
    for line in budget.get("lines") or []:
        key = (
            budget.organization,
            budget.scenario,
            budget.budget_kind,
            getdate(line.period) if line.get("period") else None,
            line.get("department") or None,
            line.get("business_line") or None,
        )
        if key in seen:
            continue
        seen.add(key)
        filters = {d: v for d, v in zip(KEY_DIMENSIONS, key, strict=True) if v}
        for dimension in ("department", "business_line"):
            if not filters.get(dimension):
                filters[dimension] = ["is", "not set"]
        filters["registrar"] = ["!=", budget.name]
        found = frappe.get_all(REGISTER, filters=filters, fields=["registrar"], limit=1, order_by="registrar", ignore_permissions=True)
        if found:
            frappe.throw(
                _("Показники за {0} сценарію „{1}“ вже є в бюджеті {2}").format(
                    formatdate(key[3], "dd.mm.yyyy"), _scenario_title(budget.scenario), found[0].registrar
                )
            )


def _scenario_title(scenario):
    return frappe.db.get_value("Planning Scenario", scenario, "title") or scenario
