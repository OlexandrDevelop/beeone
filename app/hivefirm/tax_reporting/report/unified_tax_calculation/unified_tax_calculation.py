"""ZVT-015 Unified Tax Calculation report structure.

Filling of Appendix 1 (PIT / military levy) and Appendix 4 (SSC), checks
PT-1..PT-7 and the XML export belong to the behavior tasks; this module defines
the shared filter and column contract of docs/звітність/звіт-пдфо-вз-есв.md
only. The period is always a quarter; `report_kind` switches the indicator set.
"""

from copy import deepcopy

REPORT_KINDS = "tax_calc_pit\nssc_report"
REPORT_TYPES = "original\nnew_original\ncorrecting"

FILTERS = [
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization", "reqd": 1},
    {"fieldname": "report_kind", "label": "Report Kind", "fieldtype": "Select",
     "options": REPORT_KINDS, "default": "tax_calc_pit", "reqd": 1},
    {"fieldname": "year", "label": "Year", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "period_number", "label": "Period Number", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "report_type", "label": "Report Type", "fieldtype": "Select",
     "options": REPORT_TYPES, "default": "original", "reqd": 1},
    {"fieldname": "include_dismissed", "label": "Include Dismissed", "fieldtype": "Check",
     "default": 1},
]

COLUMNS = [
    {"fieldname": "row_no", "label": "No", "fieldtype": "Int", "width": 50},
    {"fieldname": "tin", "label": "TIN", "fieldtype": "Data", "width": 110},
    {"fieldname": "full_name", "label": "Full Name", "fieldtype": "Data", "width": 220},
    {"fieldname": "income_code", "label": "Income Code", "fieldtype": "Data", "width": 90},
    {"fieldname": "ssc_category", "label": "SSC Category", "fieldtype": "Data", "width": 90},
    {"fieldname": "earning_type", "label": "Earning Type", "fieldtype": "Data", "width": 150},
    {"fieldname": "accrued", "label": "Accrued", "fieldtype": "Currency", "width": 120},
    {"fieldname": "paid", "label": "Paid", "fieldtype": "Currency", "width": 120},
    {"fieldname": "pit_accrued", "label": "PIT Accrued", "fieldtype": "Currency", "width": 120},
    {"fieldname": "pit_withheld", "label": "PIT Withheld", "fieldtype": "Currency", "width": 120},
    {"fieldname": "military_levy_accrued", "label": "Military Levy Accrued",
     "fieldtype": "Currency", "width": 120},
    {"fieldname": "military_levy_withheld", "label": "Military Levy Withheld",
     "fieldtype": "Currency", "width": 120},
    {"fieldname": "social_benefit_code", "label": "Social Benefit Code",
     "fieldtype": "Data", "width": 90},
    {"fieldname": "social_benefit", "label": "Social Benefit", "fieldtype": "Currency",
     "width": 120},
    {"fieldname": "person_flag", "label": "Person Flag", "fieldtype": "Data", "width": 110},
    {"fieldname": "ssc_base", "label": "SSC Base", "fieldtype": "Currency", "width": 120},
    {"fieldname": "ssc_accrued", "label": "SSC Accrued", "fieldtype": "Currency", "width": 120},
    {"fieldname": "ssc_withheld", "label": "SSC Withheld", "fieldtype": "Currency", "width": 120},
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)
