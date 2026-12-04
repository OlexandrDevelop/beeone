# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Cache of the Manager Dashboard widgets (docs/компанія/монітор-керівника.md, "Оформлення").

Key: widget, organizations, period, display currency, `compare_previous`, user and his organization permissions.
Lifetime: the constant `dashboard_cache_minutes` (0 = no cache). A write to a source register drops the widget cache
through `invalidate_for_register`, called by the code that posts or unposts the movements.
"""

from __future__ import annotations

import hashlib
import json
import time

import frappe

from beeone_app.company.dashboard import params as dashboard_params
from beeone_app.company.settings import dashboard_cache_ttl_seconds

REGISTER_WIDGETS = {
    "Cash Balance": ("cash", "income_expense", "cash_gaps"),
    "Customer Settlements": ("receivables",),
    "Supplier Settlements": ("payables",),
    "Sales Register": ("sales", "sales_trend"),
    "Stock": ("stock",),
    "Customer Orders Register": ("orders",),
}
ALIASES = {
    "Грошові кошти": "Cash Balance",
    "Розрахунки з покупцями": "Customer Settlements",
    "Розрахунки з постачальниками": "Supplier Settlements",
    "Продажі": "Sales Register",
    "Запаси на складах": "Stock",
    "Замовлення покупців": "Customer Orders Register",
}

_PREFIX = "hf_dashboard"


def _store():
    return frappe.cache()


def _version_key(widget_id: str) -> str:
    return f"{_PREFIX}:version:{widget_id}"


def _version(widget_id: str) -> int:
    return int(_store().get_value(_version_key(widget_id)) or 0)


def cache_key(widget_id: str, params: dict, user: str | None = None) -> str:
    user = user or frappe.session.user
    organizations = sorted(dashboard_params.resolve_organizations(params, user))
    payload = {
        "widget": widget_id,
        "organizations": organizations,
        "allowed": sorted(dashboard_params.allowed_organizations(user)),
        "period": (params or {}).get("period"),
        "display_currency": (params or {}).get("display_currency"),
        "compare_previous": int(bool((params or {}).get("compare_previous"))),
        "user": user,
        "version": _version(widget_id),
    }
    digest = hashlib.sha1(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()
    return f"{_PREFIX}:{widget_id}:{digest}"


def get_or_compute(widget_id: str, params: dict, compute, refresh: bool = False):
    """Cached result of `compute()`; `refresh` bypasses the stored value and renews it."""
    ttl = dashboard_cache_ttl_seconds()
    if ttl <= 0:
        return compute()
    key = cache_key(widget_id, params)
    if not refresh:
        stored = _store().get_value(key)
        if stored and time.time() - stored["at"] <= ttl:
            return stored["data"]
    data = compute()
    _store().set_value(key, {"at": time.time(), "data": data})
    return data


def invalidate_widget(widget_id: str) -> None:
    _store().set_value(_version_key(widget_id), _version(widget_id) + 1)


def invalidate_for_register(register: str) -> None:
    """Drop the cache of the widgets that read `register` (an English doctype name or the Ukrainian title)."""
    for widget_id in REGISTER_WIDGETS.get(ALIASES.get(register, register), ()):
        invalidate_widget(widget_id)
