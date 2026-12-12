# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Norms of the fixed asset groups by ПКУ (T-2828): minimum useful life (ст. 138.3.3), the cost threshold (ст. 14.1.138)
and the warnings on a cost that does not fit the group.

The register «Asset Group Norm» wins; without a record valid on the date the initial values of
`enums.TAX_FIXED_GROUPS` apply. Source of truth: docs/майно/необоротні-активи.md › А1, А4."""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from beeone_app.assets import enums

NORM_DOCTYPE = "Asset Group Norm"
THRESHOLD_FROM = "2015-01-01"
LOW_VALUE_GROUP = "low_value"
COMPUTERS = "pku_4_computers"
MACHINERY = "pku_4_machinery"


def initial_norm(tax_group):
    for ident, _name, months, threshold in enums.TAX_FIXED_GROUPS:
        if ident == tax_group:
            return {"min_life_months": months or 0, "cost_threshold": threshold or 0}
    return {"min_life_months": 0, "cost_threshold": 0}


def norm(tax_group, on_date):
    """{min_life_months, cost_threshold, useful_life_months, depreciation_method} valid on the date."""
    if frappe.db.exists("DocType", NORM_DOCTYPE):
        found = frappe.db.get_all(
            NORM_DOCTYPE,
            filters={"tax_group": tax_group, "valid_from": ("<=", getdate(on_date))},
            fields=["min_life_months", "cost_threshold", "useful_life_months", "depreciation_method"],
            order_by="valid_from desc",
            limit_page_length=1,
        )
        if found:
            return dict(found[0])
    return initial_norm(tax_group)


def min_life(tax_group, on_date, cost=None):
    """The minimum useful life, months. The computers of the group 4 have 2 years only above the threshold, below it
    the common term of the group 4 applies."""
    if tax_group == COMPUTERS and cost is not None and flt(cost) <= flt(norm(tax_group, on_date).get("cost_threshold")):
        tax_group = MACHINERY
    return int(norm(tax_group, on_date).get("min_life_months") or 0)


def cost_threshold(on_date, tax_group=None):
    """The cost above which an object is a fixed asset (14.1.138); the group record, else the common threshold."""
    value = flt((norm(tax_group, on_date) if tax_group else {}).get("cost_threshold"))
    return value or flt(enums.FIXED_ASSET_TAX_THRESHOLD)


def cost_warnings(asset, cost, on_date):
    """Non-blocking messages when the cost does not fit the group: a fixed asset up to the threshold (it may be a
    low-value asset), a low-value asset above it."""
    values = frappe.db.get_value("Fixed Asset", asset, ["asset_group", "tax_group", "title"], as_dict=True) if asset else None
    if not values or flt(cost) <= 0:
        return []
    threshold = cost_threshold(on_date, values.tax_group)
    title = values.title or asset
    if values.asset_group == LOW_VALUE_GROUP:
        if flt(cost) > threshold:
            return [_("Малоцінний актив „{0}“: вартість {1} перевищує поріг {2} грн (ПКУ 14.1.138)").format(title, flt(cost), threshold)]
    elif values.asset_group in enums.ASSET_GROUP_TAX_GROUPS and values.asset_group not in ("land", "intangible", "library"):
        if flt(cost) <= threshold:
            return [_("Основний засіб „{0}“: вартість {1} не перевищує {2} грн — за ПКУ 14.1.138 це не основний засіб").format(title, flt(cost), threshold)]
    return []


def warn(asset, cost, on_date):
    for message in cost_warnings(asset, cost, on_date):
        frappe.msgprint(message, indicator="orange", alert=True)


def ensure_defaults():
    """Seed the register with the initial norms (idempotent: only a group without any record gets one)."""
    if not frappe.db.exists("DocType", NORM_DOCTYPE) or not frappe.db.table_exists(NORM_DOCTYPE):
        return
    for ident, _name, months, threshold in enums.TAX_FIXED_GROUPS:
        if frappe.db.exists(NORM_DOCTYPE, {"tax_group": ident}):
            continue
        frappe.get_doc(
            {
                "doctype": NORM_DOCTYPE,
                "tax_group": ident,
                "valid_from": THRESHOLD_FROM,
                "depreciation_method": "none" if ident in ("pku_1", "pku_13") else "straight_line",
                "useful_life_months": months or 0,
                "min_life_months": months or 0,
                "cost_threshold": threshold or 0,
            }
        ).insert(ignore_permissions=True)
