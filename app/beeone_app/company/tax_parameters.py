# Copyright (c) 2026, BeeOne contributors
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

SSC_MAX_BASIS = "Закон про ЄСВ ст. 1 (максимальна база — 20 мінзарплат = 172 940 грн)"
# T-2830: the seed of 15 minimum wages before 2025; a record with this value and comment is corrected by the patch
SSC_MAX_BASIS_OLD = "Закон про ЄСВ ст. 1 (максимальна база — 15 мінзарплат = 129 705 грн)"

# Other 2026 initial values: docs/звітність/регістр-параметри-податків.md (Початкові значення на 2026 рік).
# (parameter, value, basis). The single tax rates and income limits are above and in the accounting policy.
# deadline_days is not seeded: its values are per report kind (report_kinds.py), the register only overrides them.
# ep_staff_limit has one record per group, told apart by the comment (the docs ask for separate records).
GENERAL_SEED_RECORDS = [
    ("min_wage", 8647, "Закон про Держбюджет-2026"),
    ("living_wage", 3328, "Закон про Держбюджет-2026"),
    ("ssc_rate", 22, "Закон про ЄСВ ст. 8"),
    ("ssc_max_multiplier", 20, SSC_MAX_BASIS),
    ("pit_rate", 18, "ПКУ ст. 167.1"),
    ("military_levy_rate", 5, "ПКУ п. 161 підр. 1 розд. XX"),
    ("military_levy_ep12_share", 10, "ПКУ підр. 1 розд. XX (ЄП 1–2 груп, 864,70 грн/міс)"),
    ("military_levy_ep3_rate", 1, "ПКУ підр. 1 розд. XX (ЄП 3 групи)"),
    ("psp_share", 50, "ПКУ ст. 169.1.1 (1 664 грн)"),
    ("psp_income_multiplier", 1.4, "ПКУ ст. 169.4.1 (граничний дохід 3 328 × 1,4 = 4 659,20 → 4 660 грн)"),
    ("profit_tax_rate", 18, "ПКУ ст. 136"),
    ("pit_dividend_rate", 5, "ПКУ ст. 167.5.2"),
    ("pit_dividend_rate_other", 9, "ПКУ ст. 167.5.4"),
    ("ep_staff_limit", 0, "ЄП 1 група; ПКУ ст. 291.4"),
    ("ep_staff_limit", 10, "ЄП 2 група; ПКУ ст. 291.4"),
    ("vat_registration_limit", 1000000, "ПКУ ст. 181.1 (з 2026 р.)"),
    ("pn_register_days", 15, "ПКУ ст. 201.10 (календарних днів)"),
    ("pn_threshold_no_request", 200, "ПКУ ст. 198.2 (ПН на вимогу покупця — операції до 200 грн включно)"),
    ("credit_period_days", 365, "ПКУ ст. 198.6 (право на податковий кредит — 365 днів)"),
    ("prro_offline_limit_hours", 36, "Порядок ДПС для ПРРО (офлайн-режим не довше 36 годин)"),
    ("shift_max_hours", 24, "Порядок ДПС для ПРРО (зміна не довша 24 годин)"),
    ("vat_return_quarterly_limit", 0, "ПКУ ст. 202.2 (поріг не застосовується: період визначає система оподаткування)"),
    ("profit_return_quarterly_threshold", 40000000, "ПКУ ст. 137.4"),
    ("profit_diff_income_threshold", 40000000, "ПКУ ст. 134.1.1"),
]

# T-2830: 2025 values the payroll of 2025 is recalculated with (PSP 1 514 грн, income limit 4 240 грн; ЄСВ max 160 000 грн)
SEED_DATE_2025 = "2025-01-01"
SEED_RECORDS_2025 = [
    ("min_wage", 8000, "Закон про Держбюджет-2025"),
    ("living_wage", 3028, "Закон про Держбюджет-2025"),
    ("ssc_max_multiplier", 20, "Закон про ЄСВ ст. 1 (максимальна база — 20 мінзарплат = 160 000 грн)"),
    ("psp_share", 50, "ПКУ ст. 169.1.1 (1 514 грн)"),
    ("psp_income_multiplier", 1.4, "ПКУ ст. 169.4.1 (граничний дохід 3 028 × 1,4 = 4 239,20 → 4 240 грн)"),
    # T-3039: single tax of 2025 (ПКУ ст. 291.4, 293.2, 293.3), ЄСВ (ст. 8 Закону 2464-VI) and the military levy of the
    # single tax payers (пп. 16¹ підр. 1 розд. XX ПКУ, from 01.01.2025); limits = 167 / 834 / 1167 × 8 000 грн
    ("ep1_income_limit", INCOME_LIMIT_MULTIPLIERS["ep1"] * 8000, "ПКУ ст. 291.4 (167 МЗП × 8 000 грн)"),
    ("ep2_income_limit", INCOME_LIMIT_MULTIPLIERS["ep2"] * 8000, "ПКУ ст. 291.4 (834 МЗП × 8 000 грн)"),
    ("ep3_income_limit", INCOME_LIMIT_MULTIPLIERS["ep3"] * 8000, "ПКУ ст. 291.4 (1 167 МЗП × 8 000 грн)"),
    ("ep1_rate", 10, "ПКУ ст. 293.2 (10 % прожиткового мінімуму 3 028 грн)"),
    ("ep2_rate", 20, "ПКУ ст. 293.2 (20 % мінімальної зарплати 8 000 грн)"),
    ("ep3_rate_no_vat", 5, "ПКУ ст. 293.3 (5 % доходу)"),
    ("ep3_rate_vat", 3, "ПКУ ст. 293.3 (3 % доходу, платник ПДВ)"),
    ("ssc_rate", 22, "Закон про ЄСВ ст. 8"),
    ("military_levy_ep12_share", 10, "ПКУ підр. 1 розд. XX (ЄП 1–2 груп, 10 % мінімальної зарплати, 800 грн/міс)"),
    ("military_levy_ep3_rate", 1, "ПКУ підр. 1 розд. XX (ЄП 3 групи, 1 % доходу)"),
]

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
    seed_general_tax_parameters()


def seed_general_tax_parameters(records=None, seed_date=None):
    """Create the other 2026 records of the docs table and the 2025 records (T-2830); idempotent, never overwrites an
    existing record."""
    if not frappe.db or not frappe.db.exists("DocType", "Tax Parameter"):
        return
    if records is None:
        seed_general_tax_parameters(SEED_RECORDS_2025, SEED_DATE_2025)
        records, seed_date = GENERAL_SEED_RECORDS, SEED_DATE
    for parameter, value, basis in records:
        per_group = sum(1 for r in records if r[0] == parameter) > 1
        existing = frappe.get_all(
            "Tax Parameter",
            filters={"parameter": parameter, "valid_from": seed_date, "organization": ["is", "not set"]},
            pluck="comment",
        )
        if per_group:
            own = {r[2] for r in records if r[0] == parameter}
            # skip if this group record exists or a record of the date entered by the user stands there
            if basis in existing or any(c not in own for c in existing):
                continue
        elif existing:
            continue
        doc = frappe.get_doc(
            {
                "doctype": "Tax Parameter",
                "parameter": parameter,
                "valid_from": seed_date,
                "value": value,
                "comment": basis,
            }
        )
        if per_group:
            doc.flags.ignore_validate = True  # one record per group on the same date, as the docs ask
        doc.insert(ignore_permissions=True)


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
