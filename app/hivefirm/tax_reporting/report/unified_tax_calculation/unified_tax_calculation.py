"""ZVT-015 Unified Tax Calculation report structure.

Filling of Appendix 4ДФ (PIT / military levy) and Appendix 1 (Д1) (SSC), checks
PT-1..PT-7 and the XML export belong to the behavior tasks; this module defines
the shared filter and column contract of docs/звітність/звіт-пдфо-вз-есв.md
only. The period is always a quarter; `report_kind` switches the indicator set.
The dates (columns 7, 8) and dividends (income code 109) of Appendix 4ДФ are in `appendix_4df.py`.
"""

from copy import deepcopy

import frappe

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
    {"fieldname": "hire_date", "label": "Hire Date", "fieldtype": "Date", "width": 100},
    {"fieldname": "dismissal_date", "label": "Dismissal Date", "fieldtype": "Date", "width": 100},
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


def execute(filters=None):
    """Appendix 4ДФ rows of the dividends (income code 109); `ssc_report` (Д1) has none of them."""
    from hivefirm.tax_reporting.report.unified_tax_calculation import appendix_4df

    filters = frappe._dict(filters or {})
    data = []
    if filters.report_kind != "ssc_report" and filters.organization and filters.year and filters.period_number:
        start, end = appendix_4df.quarter_bounds(filters.year, filters.period_number)
        data = appendix_4df.dividend_rows(filters.organization, start, end)
        for number, row in enumerate(data, 1):
            row["row_no"] = number
    return get_columns(), data
