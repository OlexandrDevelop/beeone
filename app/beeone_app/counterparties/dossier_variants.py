"""Standard variants of the Counterparty Dossier (KNT-061).

Source: docs/контрагенти/досьє-контрагента.md (Варіанти звіту). A variant presets `sections`, the period and,
for «Фінансовий», `currency_mode`. User variants are saved by the platform `report_variants` under the report
name and never change `VARIANTS`. Sections are always built in the fixed order of `dossier.SECTION_ORDER`.
"""

import copy

from beeone_app.counterparties import dossier

REPORT = "Counterparty Dossier"

FULL = "Повне досьє"
FOR_MANAGER = "Для менеджера"
FINANCIAL = "Фінансовий"
SALES = "Продажі"
PURCHASES = "Закупівлі"

DEFAULT_VARIANT = FULL

# `period`: a rolling period, see `period_bounds`; `sections: None` — all of them
VARIANTS = {
    FULL: {"sections": None, "period": "current_year"},
    FOR_MANAGER: {
        "sections": ["general", "contacts", "open_orders", "settlements", "crm"],
        "period": "last_3_months",
    },
    FINANCIAL: {
        "sections": ["general", "settlements", "payments", "contracts"],
        "filters": {"currency_mode": "contract"},
    },
    SALES: {"sections": ["general", "sales", "open_orders"], "period": "current_year"},
    PURCHASES: {
        "sections": ["general", "purchases", "open_orders", "settlements"],
        "period": "current_year",
    },
}

PERIODS = ("current_year", "current_quarter", "last_3_months", "last_12_months")


def list_variants() -> list:
    """Names of the standard variants, the default first."""
    return list(VARIANTS)


def get_variant(name=None) -> dict:
    """A copy of a standard variant with `sections` in the fixed order (all of them when not limited)."""
    import frappe

    name = name or DEFAULT_VARIANT
    if name not in VARIANTS:
        frappe.throw(f"Невідомий варіант звіту: {name}")
    settings = copy.deepcopy(VARIANTS[name])
    chosen = settings.get("sections")
    settings["sections"] = [s for s in dossier.SECTION_ORDER if chosen is None or s in chosen]
    return settings


def period_bounds(kind, today=None) -> tuple:
    """`(date_from, date_to)` of a rolling period counted from `today` (default — the current date)."""
    from frappe.utils import add_months, getdate

    today = getdate(today)
    if kind == "current_year":
        return today.replace(month=1, day=1), today
    if kind == "current_quarter":
        return today.replace(month=(today.month - 1) // 3 * 3 + 1, day=1), today
    if kind == "last_3_months":
        return getdate(add_months(today, -3)), today
    if kind == "last_12_months":
        return getdate(add_months(today, -12)), today
    raise ValueError(f"unknown period: {kind}")


def apply(filters, name=None, today=None) -> dict:
    """Parameters of the variant applied to `filters` (a copy): sections, preset parameters, rolling period."""
    settings = get_variant(name)
    result = dict(filters or {})
    result.update(settings.get("filters", {}))
    result["sections"] = settings["sections"]
    if settings.get("period"):
        result["date_from"], result["date_to"] = period_bounds(settings["period"], today)
    return result


def save_variant(title, settings, user=None, is_default=False, is_shared=False):
    """Save a user variant via the platform `report_variants`; the standard variants are not touched."""
    from frappe.beeone import report_variants

    return report_variants.save_variant(REPORT, title, settings, user=user, is_default=is_default, is_shared=is_shared)


def get_user_variant(title=None, name=None, user=None):
    from frappe.beeone import report_variants

    return report_variants.get_variant(REPORT, title=title, name=name, user=user)
