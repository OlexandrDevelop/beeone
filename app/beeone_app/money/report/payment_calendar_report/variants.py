"""Report variants of the Payment Calendar Report (GRO-320): «Прогноз залишку», «За контрагентами»,
«Прострочені платежі», «Касові розриви» (T-2789). A variant is the filter ``variant``; it presets the parameters and the grouping.
Source: docs/гроші/звіт-платіжний-календар.md, "Варіанти звіту"."""

import frappe
from frappe import _

FORECAST = "Прогноз залишку"
BY_COUNTERPARTIES = "За контрагентами"
OVERDUE = "Прострочені платежі"
GAPS = "Касові розриви"

# grouping levels, outermost first
DIRECTION, ITEM, COUNTERPARTY, DOCUMENT = "direction", "cash_flow_item", "counterparty", "planning_document"
DEFAULT_LEVELS = (DIRECTION, ITEM, COUNTERPARTY, DOCUMENT)

VARIANTS = {
    FORECAST: {"levels": (DIRECTION, ITEM), "periodicity": "day", "overdue_only": False},
    BY_COUNTERPARTIES: {"levels": (COUNTERPARTY, DOCUMENT), "periodicity": None, "overdue_only": False},
    OVERDUE: {"levels": (DOCUMENT,), "periodicity": None, "overdue_only": True},
    GAPS: {"levels": (DOCUMENT,), "periodicity": None, "overdue_only": False, "gaps_only": True},
}


def get_variants():
    """Names of the predefined variants, in the order of the docs."""
    return list(VARIANTS)


def get_variant(name):
    """Settings of a variant; the empty name is the full default grouping."""
    if not name:
        return {"levels": DEFAULT_LEVELS, "periodicity": None, "overdue_only": False}
    if name not in VARIANTS:
        frappe.throw(_("Невідомий варіант звіту: {0}").format(name))
    return VARIANTS[name]


def apply(filters):
    """Preset `filters` (a frappe._dict) by the chosen variant; returns the same dict."""
    variant = get_variant(filters.get("variant"))
    if variant["periodicity"]:
        filters.periodicity = variant["periodicity"]
    if variant["overdue_only"] or variant.get("gaps_only"):
        filters.include_overdue = 1
    return filters
