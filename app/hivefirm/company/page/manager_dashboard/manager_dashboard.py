# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

import frappe

from hivefirm.company import enums
from hivefirm.company.dashboard import cache, currency, registry
from hivefirm.company.dashboard import params as dashboard_params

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
        "variants": [{"id": k, **v} for k, v in registry.VARIANTS.items()],
    }
