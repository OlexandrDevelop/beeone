# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Single tax rates and income limits of 2026 in the Tax Parameter register (KOM-139).

Source: docs/компанія/облікова-політика.md (Ставки й ліміти єдиного податку на 2026 рік).
The register structure and min_wage / living_wage / vat_registration_limit belong to the reporting subsystem
(docs/звітність/регістр-параметри-податків.md); this module only seeds and reads the single tax values.
"""

import frappe
from frappe.utils import getdate

SEED_DATE = "2026-01-01"
MIN_WAGE_2026 = 8647

# income limit in minimum wages per group (PKU art. 291)
INCOME_LIMIT_MULTIPLIERS = {"ep1": 167, "ep2": 834, "ep3": 1167}

# group 4 has no seed records: no income limit, the rate is a user-entered share of the land valuation
SEED_VALUES = {
    "ep1_income_limit": INCOME_LIMIT_MULTIPLIERS["ep1"] * MIN_WAGE_2026,
    "ep2_income_limit": INCOME_LIMIT_MULTIPLIERS["ep2"] * MIN_WAGE_2026,
    "ep3_income_limit": INCOME_LIMIT_MULTIPLIERS["ep3"] * MIN_WAGE_2026,
    "ep1_rate": 10,
    "ep2_rate": 20,
    "ep3_rate_no_vat": 5,
    "ep3_rate_vat": 3,
}

RATE_PARAMETERS = {"simplified_1": "ep1_rate", "simplified_2": "ep2_rate"}
INCOME_LIMIT_PARAMETERS = {
    "simplified_1": "ep1_income_limit",
    "simplified_2": "ep2_income_limit",
    "simplified_3": "ep3_income_limit",
}

WARNING_SHARE = 0.8


def seed_single_tax_parameters():
    """Create the 2026 single tax records; idempotent, never overwrites an existing record of the date."""
    if not frappe.db or not frappe.db.exists("DocType", "Tax Parameter"):
        return
    for parameter, value in SEED_VALUES.items():
        if frappe.db.exists(
            "Tax Parameter",
            {"parameter": parameter, "valid_from": SEED_DATE, "organization": ["is", "not set"]},
        ):
            continue
        frappe.get_doc(
            {
                "doctype": "Tax Parameter",
                "parameter": parameter,
                "valid_from": SEED_DATE,
                "value": value,
            }
        ).insert(ignore_permissions=True)


def _slice_value(parameter, organization, date):
    filters = {"parameter": parameter, "valid_from": ("<=", getdate(date)), "organization": ["is", "not set"]}
    if organization:
        filters["organization"] = organization
    rows = frappe.get_all(
        "Tax Parameter",
        filters=filters,
        fields=["value"],
        order_by="valid_from desc, creation desc",
        limit=1,
    )
    return rows[0].value if rows else None


def tax_parameter(parameter, organization, date):
    """Parameter value on a date: the organization record if any, else the common one; None if none."""
    if organization:
        value = _slice_value(parameter, organization, date)
        if value is not None:
            return value
    return _slice_value(parameter, None, date)


def ep_rate_for(tax_system, vat_payer, organization, date):
    """Single tax rate of the group (the maximum for groups 1 and 2); None for general system and group 4."""
    if tax_system == "simplified_3":
        parameter = "ep3_rate_vat" if vat_payer else "ep3_rate_no_vat"
    else:
        parameter = RATE_PARAMETERS.get(tax_system)
    if not parameter:
        return None
    return tax_parameter(parameter, organization, date)


def income_limit_for(tax_system, organization, date):
    """Annual income limit of groups 1-3; None for other systems (group 4 has no income limit)."""
    parameter = INCOME_LIMIT_PARAMETERS.get(tax_system)
    if not parameter:
        return None
    return tax_parameter(parameter, organization, date)


def compute_income_limits(min_wage):
    """Money limits of groups 1-3 for a new record with a new minimum wage; old records stay as they are."""
    return {group: multiplier * min_wage for group, multiplier in INCOME_LIMIT_MULTIPLIERS.items()}


def limit_usage_level(income, limit):
    """'limit_100' at 100 % of the limit and above, 'warning_80' at 80 % and above, else None."""
    if not limit or income is None:
        return None
    if income >= limit:
        return "limit_100"
    if income >= WARNING_SHARE * limit:
        return "warning_80"
    return None
