"""GRO-312: Cash Balance Report — the four predefined variants and the drill-down.

A variant is the filter ``variant``; it presets the parameters and the grouping. User variants are saved
by the platform `report_variants` under the report name and never change the predefined ones.
Drill-down: `drilldown(row_key, column, filters)`; `row_key` is the group path of the row (the `row_key`
of the rows `execute` returns): {organization, cash_kind, cash_account, currency, cash_flow_item,
acquiring_terminal}, a dict or its JSON.
"""

import json

import frappe
from frappe import _
from frappe.utils import flt, getdate

REPORT = "Cash Balance Report"

ON_DATE = "Залишки на дату"
CASH_DESKS = "За касами"
ACCOUNTS = "За рахунками"
IN_TRANSIT = "Гроші в дорозі"
VARIANTS = (ON_DATE, CASH_DESKS, ACCOUNTS, IN_TRANSIT)

# grouping of every variant, outermost first
GROUPING = {
    ON_DATE: ["cash_account"],
    CASH_DESKS: ["organization", "cash_account"],
    ACCOUNTS: ["organization", "cash_account", "currency"],
    IN_TRANSIT: ["acquiring_terminal"],
}
KEY_FIELDS = ("organization", "cash_kind", "cash_account", "currency", "cash_flow_item", "acquiring_terminal")


def list_variants():
    """Names of the predefined variants."""
    return list(VARIANTS)


def hidden_measures(filters):
    """Measures a variant does not show: «Залишки на дату» has no turnovers."""
    return ("receipt", "expense") if filters.get("variant") == ON_DATE else ()


def apply(filters):
    """Preset `filters` (a frappe._dict) by the chosen variant; returns the same dict. Before the filter check."""
    variant = filters.get("variant")
    if not variant:
        return filters
    if variant not in VARIANTS:
        frappe.throw(_("Невідомий варіант звіту: {0}").format(variant))
    filters.group_by = list(GROUPING[variant])
    if variant == ON_DATE:
        if filters.get("period_to"):
            filters.period_from = filters.period_to
    elif variant == CASH_DESKS:
        filters.cash_kind = "cash"
    elif variant == ACCOUNTS:
        filters.cash_kind = "bank"
        filters.amount_in = "cash_currency"  # the currency level exists only in the cash currency mode
    elif variant == IN_TRANSIT:
        filters.show_in_transit = 1
    return filters


def save_variant(title, settings, user=None, is_default=False, is_shared=False):
    """Save a user variant via the platform `report_variants`."""
    from frappe.beeone import report_variants

    return report_variants.save_variant(REPORT, title, settings, user=user, is_default=is_default, is_shared=is_shared)


def get_variant(title=None, name=None, user=None):
    from frappe.beeone import report_variants

    return report_variants.get_variant(REPORT, title=title, name=name, user=user)


def _parse_key(row_key):
    if isinstance(row_key, str):
        try:
            row_key = json.loads(row_key)
        except ValueError:
            row_key = {"cash_account": row_key}
    return {k: v for k, v in (row_key or {}).items() if k in KEY_FIELDS and v not in (None, "")}


def _card(key):
    """{doctype, name} of the cash box / bank account / acquiring terminal the row stands for."""
    name = key.get("acquiring_terminal") if key.get("cash_kind") == "transit" else key.get("cash_account")
    name = name or key.get("acquiring_terminal")
    if not name:
        return None
    if key.get("cash_kind") == "transit" or (key.get("acquiring_terminal") and not key.get("cash_account")):
        return {"doctype": "Acquiring Terminal", "name": name}
    doctype = frappe.db.get_value("Cash Balance", {"cash_account": name}, "cash_account_type")
    if not doctype:
        doctype = "Cash Box" if key.get("cash_kind") != "bank" else "Bank Account"
    return {"doctype": doctype, "name": name}


def _conditions(filters, key, fields):
    """Report parameters narrowed by the row: the row's value of a field wins over the report's."""
    merged = {f: filters.get(f) for f in ("organization", "cash_kind", "cash_account", "currency")}
    merged.update(key)
    return [[f, "=", merged[f]] for f in fields if merged.get(f)]


def drilldown(row_key, column, filters=None):
    """What a double click opens: a card (name), or the list of registrar documents behind the amount."""
    from beeone_app.money.report.cash_balance_report.cash_balance_report import validate_filters

    filters = validate_filters(apply(frappe._dict(filters or {})))
    key = _parse_key(row_key)
    if column in (None, "", "label", "cash_account", "name"):
        return _card(key)
    if column not in ("receipt", "expense", "opening", "closing", "in_transit"):
        frappe.throw(_("Невідома колонка: {0}").format(column))
    amount_field = "amount_currency" if filters.amount_in == "cash_currency" else "amount"
    if column == "in_transit" or key.get("cash_kind") == "transit":
        return _transit_documents(filters, key, amount_field)
    return _register_documents(filters, key, column, amount_field)


def _register_documents(filters, key, column, amount_field):
    conditions = _conditions(filters, key, ("organization", "cash_kind", "cash_account", "currency"))
    if key.get("cash_flow_item"):
        conditions.append(["cash_flow_item", "=", key["cash_flow_item"]])
    period_from, period_to = getdate(filters.period_from), getdate(filters.period_to)
    if column == "opening":
        conditions.append(["posting_date", "<", period_from])
    elif column == "closing":
        conditions.append(["posting_date", "<=", period_to])
    else:
        conditions += [["posting_date", "between", [period_from, period_to]], ["direction", "=", column]]
    rows = frappe.get_list(
        "Cash Balance",
        filters=conditions,
        fields=[
            "posting_date", "posting_time", "registrar_type", "registrar", "line_no", "counterparty",
            "cash_flow_item", "direction", amount_field,
        ],
        order_by="posting_date, posting_time, registrar, line_no",
        limit_page_length=0,
    )
    signed = column in ("opening", "closing")
    return [
        {
            "date": row.posting_date,
            "document_type": row.registrar_type,
            "document": row.registrar,
            "counterparty": row.counterparty,
            "cash_flow_item": row.cash_flow_item,
            # opening/closing show the stored sign; the expense column shows the expense as a positive number
            "amount": (-1 if row.direction == "expense" and not signed else 1) * flt(row.get(amount_field), 2),
        }
        for row in rows
    ]


def _transit_documents(filters, key, amount_field):
    """Acquiring Settlements movements of the agreement up to the end of the period."""
    conditions = [["posting_date", "<=", getdate(filters.period_to)]]
    merged = {"organization": filters.get("organization"), "currency": filters.get("currency")}
    merged.update({k: v for k, v in key.items() if k in ("organization", "currency", "acquiring_terminal")})
    if key.get("cash_kind") == "transit" and key.get("cash_account") and not key.get("acquiring_terminal"):
        merged["acquiring_terminal"] = key["cash_account"]
    conditions += [[f, "=", v] for f, v in merged.items() if v]
    rows = frappe.get_list(
        "Acquiring Settlements",
        filters=conditions,
        fields=[
            "posting_date", "posting_time", "registrar_type", "registrar", "line_no",
            "settlement_document_type", "settlement_document", "direction", amount_field,
        ],
        order_by="posting_date, posting_time, registrar, line_no",
        limit_page_length=0,
    )
    return [
        {
            "date": row.posting_date,
            "document_type": row.registrar_type or row.settlement_document_type,
            "document": row.registrar or row.settlement_document,
            "counterparty": None,
            "cash_flow_item": None,
            "amount": flt(row.get(amount_field), 2),
        }
        for row in rows
    ]
