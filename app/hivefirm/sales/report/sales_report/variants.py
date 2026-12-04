"""PRD-172: standard variants of the Sales Report.

Source: docs/продажі/звіт-продажі.md (Варіанти звіту, Відкриті питання). A variant presets `group_by` (the
levels for `compose.compose`) and the parameters. User variants are saved by the platform `report_variants`
under the report name and never change `VARIANTS`.
"""

import copy

import frappe
from frappe import _
from frappe.utils import nowdate

REPORT = "Sales Report"

BY_ITEMS = "Продажі за номенклатурою"
BY_COUNTERPARTIES = "Продажі за контрагентами"
BY_MANAGERS = "Продажі за менеджерами"
BY_MONTHS = "Продажі за місяцями"
ABC = "ABC-аналіз"
RETURNS = "Повернення"

# `period: "year"` — from 1 January of the current year to today
VARIANTS = {
    BY_ITEMS: {"group_by": ["item", "item_variant"]},
    BY_COUNTERPARTIES: {"group_by": ["counterparty", "contract", "sales_document"]},
    BY_MANAGERS: {"group_by": ["responsible", "counterparty"]},
    BY_MONTHS: {"group_by": ["month", "item"], "period": "year"},
    ABC: {"group_by": ["item"], "sort": "share_percent", "abc_a_percent": 80, "abc_b_percent": 95},
    RETURNS: {"group_by": ["counterparty", "sales_document"], "filters": {"include_returns": "only"}},
}

# names from the open questions of the document
ALIASES = {
    "Продажі": BY_ITEMS,
    "Продажі в динаміці": BY_MONTHS,
    "Продажі з собівартістю": BY_ITEMS,
}
# the alias presets on top of the variant it resolves to
ALIAS_FILTERS = {"Продажі з собівартістю": {"show_profit": 1}}


def list_variants() -> list:
    """Names of the standard variants."""
    return list(VARIANTS)


def resolve(name) -> str:
    """The standard variant name for a name or an alias."""
    name = ALIASES.get(name, name)
    if name not in VARIANTS:
        frappe.throw(_("Невідомий варіант звіту: {0}").format(name))
    return name


def get_variant(name) -> dict:
    """A copy of the settings of a standard variant (or alias): `group_by`, `filters`, `sort`, ABC thresholds."""
    settings = copy.deepcopy(VARIANTS[resolve(name)])
    alias_filters = ALIAS_FILTERS.get(name)
    if alias_filters:
        settings["filters"] = {**settings.get("filters", {}), **alias_filters}
    return settings


def year_period(today=None) -> tuple:
    """1 January of the current year and today."""
    today = str(today or nowdate())
    return f"{today[:4]}-01-01", today


def apply(filters, name) -> dict:
    """Parameters of the variant applied to `filters` (a copy): the preset parameters, the period of the year."""
    settings = get_variant(name)
    result = dict(filters or {})
    result.update(settings.get("filters", {}))
    if settings.get("period") == "year":
        result["date_from"], result["date_to"] = year_period()
    result["group_by"] = settings["group_by"]
    return result


def save_variant(title, settings, user=None, is_default=False, is_shared=False):
    """Save a user variant via the platform `report_variants`; the standard variants are not touched."""
    from frappe.beeone import report_variants

    return report_variants.save_variant(REPORT, title, settings, user=user, is_default=is_default, is_shared=is_shared)


def get_user_variant(title=None, name=None, user=None):
    from frappe.beeone import report_variants

    return report_variants.get_variant(REPORT, title=title, name=name, user=user)
