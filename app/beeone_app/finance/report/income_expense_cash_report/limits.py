"""Income limit of the single tax group of an organization for the «Частка ліміту» column (FIN-323)."""

from frappe.utils import flt

from beeone_app.company.policy import last_values
from beeone_app.company.tax_parameters import income_limit_for

SHARE_PRECISION = 1


def get_income_limit(organization, date):
    """Annual income limit (UAH) of the group on the date; None for the general system and group 4 (no limit).

    The group is the `tax_system` of the accounting policy on the date; the value is the slice of the
    single tax limits (Tax Parameter register) on the same date.
    """
    policy = last_values(organization, date)
    if not policy:
        return None
    limit = income_limit_for(policy.tax_system, organization, date)
    return flt(limit) or None


def limit_share(income_ytd, limit):
    """Share of the limit used, percent with 1 decimal; None without a limit."""
    if not limit:
        return None
    return flt(flt(income_ytd) / flt(limit) * 100, SHARE_PRECISION)
