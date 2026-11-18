# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

import frappe

from hivefirm.company import enums
from hivefirm.company.dashboard import registry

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


@frappe.whitelist()
def get_dashboard(params=None) -> dict:
    """Return the computed widgets; read-only. Widgets with `compute(params)` are added by KOM-178…KOM-180."""
    _check_access()
    params = _normalize(params)
    widgets = []
    for widget in registry.widgets_in_order():
        compute = widget.get("compute")
        if compute is None:
            continue
        data = compute(params) or {}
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
