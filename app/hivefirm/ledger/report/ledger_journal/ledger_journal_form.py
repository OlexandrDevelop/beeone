# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-132: parameter behaviour of the «Ledger Journal».

Source of truth: docs/бухоблік/звіт-журнал-проводок.md, "Параметри і відбори › Поведінка".
"""

import json

import frappe

PERIOD_FIELDS = ("date_from", "date_to", "registrar_type")


def _filters(filters):
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    return filters or {}


@frappe.whitelist()
def params_state(filters=None):
    """Availability of the parameters: a filled registrar locks the period and the type."""
    filled = bool(_filters(filters).get("registrar"))
    return {name: {"read_only": 1 if filled else 0} for name in PERIOD_FIELDS}


@frappe.whitelist()
def from_context(registrar_type, registrar=None, rule_code=None):
    """Filters for opening the journal from the document movements or a closing step."""
    out = {"registrar_type": registrar_type}
    if registrar:
        out["registrar"] = registrar
    if rule_code:
        out["rule_code"] = rule_code
    return out


def from_closing_step(step):
    """Filters for a period-closing step: its closing document and the step's rule code."""
    get = step.get if hasattr(step, "get") else lambda key, default=None: getattr(step, key, default)
    return from_context(get("registrar_type"), get("registrar"), get("rule_code"))
