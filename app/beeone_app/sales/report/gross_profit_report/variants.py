"""PRD-181: standard variants of the Gross Profit Report.

Source: docs/продажі/звіт-валовий-прибуток.md (Варіанти звіту). A variant presets `group_by` (the levels for
`compose.compose`). User variants are saved by the platform `report_variants` under the report name and never
change `VARIANTS`.
"""

import copy

import frappe
from frappe import _

REPORT = "Gross Profit Report"

BY_ITEMS = "За номенклатурою"
BY_COUNTERPARTIES = "За контрагентами"
BY_MANAGERS = "За менеджерами"
BY_DEPARTMENTS = "За підрозділами"
BY_MONTHS = "За місяцями"

VARIANTS = {
    BY_ITEMS: {"group_by": ["item"]},
    BY_COUNTERPARTIES: {"group_by": ["counterparty", "item"]},
    BY_MANAGERS: {"group_by": ["responsible", "item"]},
    BY_DEPARTMENTS: {"group_by": ["department", "business_line"]},
    BY_MONTHS: {"group_by": ["month", "department"]},
}


def list_variants() -> list:
    """Names of the standard variants."""
    return list(VARIANTS)


def resolve(name) -> str:
    if name not in VARIANTS:
        frappe.throw(_("Невідомий варіант звіту: {0}").format(name))
    return name


def get_variant(name) -> dict:
    """A copy of the settings of a standard variant."""
    return copy.deepcopy(VARIANTS[resolve(name)])


def apply(filters, name) -> dict:
    """Parameters of the variant applied to `filters` (a copy): the grouping of the variant."""
    result = dict(filters or {})
    result["group_by"] = get_variant(name)["group_by"]
    return result


def save_variant(title, settings, user=None, is_default=False, is_shared=False):
    """Save a user variant via the platform `report_variants`; the standard variants are not touched."""
    from frappe.beeone import report_variants

    return report_variants.save_variant(REPORT, title, settings, user=user, is_default=is_default, is_shared=is_shared)


def get_user_variant(title=None, name=None, user=None):
    from frappe.beeone import report_variants

    return report_variants.get_variant(REPORT, title=title, name=name, user=user)
