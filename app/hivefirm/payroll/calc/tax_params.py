# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Slice of the Tax Parameter register on a date and the PSP amounts derived from it (ZAR-058).

Source: docs/звітність/регістр-параметри-податків.md; docs/зарплата/нарахування-зарплати.md (Алгоритми › А5).
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

TEN = Decimal(10)
CENT = Decimal("0.01")


def tax_params_on(on_date, organization=None):
    """{parameter: Decimal} with the latest value valid_from <= on_date per parameter.

    A record of the `organization` wins over the global one (empty organization) of any date not later than it."""
    rows = frappe.get_all(
        "Tax Parameter",
        filters={"valid_from": ("<=", frappe.utils.getdate(on_date))},
        or_filters=[["organization", "is", "not set"]]
        + ([["organization", "=", organization]] if organization else []),
        fields=["parameter", "value", "organization", "valid_from"],
        order_by="valid_from asc, creation asc",
    )
    result = {}
    for scope in (False, True):
        for row in rows:
            if bool(row.organization) == scope:
                result[row.parameter] = Decimal(str(row.value))
    return result


def psp_params(on_date, organization=None):
    """{"psp_amount", "psp_income_limit"} on the date: living_wage × psp_share / 100 and
    living_wage × psp_income_multiplier rounded to the nearest 10 UAH (half up); None when a parameter is missing."""
    params = tax_params_on(on_date, organization)
    try:
        living_wage = params["living_wage"]
        share = params["psp_share"]
        multiplier = params["psp_income_multiplier"]
    except KeyError:
        return None
    amount = (living_wage * share / 100).quantize(CENT, rounding=ROUND_HALF_UP)
    limit = (living_wage * multiplier / TEN).quantize(Decimal(1), rounding=ROUND_HALF_UP) * TEN
    return {"psp_amount": amount, "psp_income_limit": limit}
