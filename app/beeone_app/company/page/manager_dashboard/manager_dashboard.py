# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

import frappe

from beeone_app.company import enums
from beeone_app.company.dashboard import cache, currency, layout, registry
from beeone_app.company.dashboard import params as dashboard_params

ALLOWED_ROLES = {"Administrator", "Керівник", "Адміністратор"}

DEFAULT_PARAMS = {"organization": None, "period": "month", "display_currency": None, "compare_previous": 1}


def _check_access() -> None:
    if frappe.session.user != "Administrator" and not ALLOWED_ROLES.intersection(frappe.get_roles()):
        frappe.throw("Недостатньо прав для відкриття сторінки", frappe.PermissionError)


def _normalize(params) -> dict:
    if isinstance(params, str):
        params = frappe.parse_json(params)
    result = {**DEFAULT_PARAMS, **(params or {})}
    valid = options_list()
    if result["period"] not in valid:
        result["period"] = DEFAULT_PARAMS["period"]
    return result


def options_list() -> list[str]:
    return enums.options("periodicity").split("\n")


def _compute_widget(widget: dict, params: dict) -> dict | None:
    """Compute the widget and bring its amounts to the display currency; a missing rate is a message, not an error."""
    data = widget["compute"](params)
    if data is None:
        return None
    today = dashboard_params.current_date()
    _start, period_end = dashboard_params.period_range(params["period"], today)
    return currency.apply_display_currency(data, params, period_end, today)


@frappe.whitelist()
def get_dashboard(params=None, refresh=0) -> dict:
    """Return the computed widgets; read-only. Results are cached (`dashboard_cache_minutes`); `refresh` bypasses the cache."""
    _check_access()
    params = _normalize(params)
    refresh = bool(frappe.utils.cint(refresh))
    widgets = []
    for widget in registry.widgets_in_order():
        if widget.get("compute") is None:
            continue
        data = cache.get_or_compute(widget["id"], params, lambda w=widget: _compute_widget(w, params) or {}, refresh)
        widgets.append({k: widget[k] for k in ("id", "block", "title", "drilldown")} | data)
    return {"widgets": widgets}


@frappe.whitelist()
def get_page(params=None, variant=None, refresh=0) -> dict:
    """The page as the user sees it: widgets of the chosen report variant grouped in the blocks of the user's layout.

    A widget the user may not read is absent; a block without widgets is not shown."""
    widgets = [w for w in get_dashboard(params, refresh)["widgets"] if w.get("value") is not None or w.get("empty")]
    ids = layout.variant_widget_ids(variant, [w["id"] for w in widgets])
    chosen = [dict(w, tones=layout.tones(w)) for w in widgets if w["id"] in ids]
    return {"blocks": layout.build_blocks(chosen, layout.layout_load()), "variant": variant or "main"}


@frappe.whitelist()
def save_layout(layout_data) -> dict:
    """Order and hidden blocks of the session user («Налаштування сторінки»)."""
    _check_access()
    return layout.layout_save(frappe.session.user, layout_data)


@frappe.whitelist()
def get_variants() -> list[dict]:
    _check_access()
    return layout.list_variants()


@frappe.whitelist()
def save_variant(title, widgets) -> dict:
    """The user's own report variant."""
    _check_access()
    return layout.save_user_variant(title, frappe.parse_json(widgets) if isinstance(widgets, str) else widgets)


@frappe.whitelist()
def set_cache_minutes(minutes) -> int:
    """`dashboard_cache_minutes`; only «Адміністратор» (PermissionError for the others)."""
    return layout.set_cache_minutes(minutes)


@frappe.whitelist()
def get_layout() -> dict:
    """Static structure: parameters, blocks, widgets, indicators and variants."""
    _check_access()
    return {
        "params": [
            {"fieldname": "organization", "fieldtype": "Link", "options": "Organization", "label": "Організація"},
            {"fieldname": "period", "fieldtype": "Select", "options": enums.options("periodicity"), "default": "month", "label": "Період"},
            {"fieldname": "display_currency", "fieldtype": "Link", "options": "Currency", "label": "Валюта показу"},
            {"fieldname": "compare_previous", "fieldtype": "Check", "default": 1, "label": "Порівняти з попереднім періодом"},
        ],
        "blocks": [{"id": k, "title": v} for k, v in registry.BLOCKS.items()],
        "widgets": [{k: w[k] for k in ("id", "block", "title", "source", "condition", "drilldown")} for w in registry.widgets_in_order()],
        "indicators": [{"id": k, **v} for k, v in registry.INDICATORS.items()],
        "variants": layout.list_variants(),
        "layout": layout.layout_load(),
        "can_set_cache": frappe.session.user == "Administrator" or "Адміністратор" in frappe.get_roles(),
        "cache_minutes": frappe.utils.cint(frappe.db.get_single_value("BeeOne Settings", "dashboard_cache_minutes")),
    }
