"""ZVT-011 Profit Tax Return report structure.

Skeleton of the `profit_return` view of Regulated Report per
docs/звітність/декларація-прибуток.md. Line values (accounting turnovers,
the profit tax rate from the tax parameters register), control ratios
(PR-1..PR-4), XML export and submission belong to other tasks, so the line
templates carry no figures. Line numbers are internal; the mapping to the
official form is kept in the form-lines directory, never in this module.
"""

from copy import deepcopy

REPORT_KIND = "profit_return"
REGULATED_DOCTYPE = "Regulated Report"

PERIODICITIES = "quarter\nhalf_year\nnine_months\nyear"

VARIANTS = [
    {"id": "declaration", "label": "Declaration"},
    {"id": "tax_differences_calculation", "label": "Tax differences calculation"},
]
VARIANT_OPTIONS = "\n".join(v["id"] for v in VARIANTS)

FILTERS = [
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization", "reqd": 1},
    {"fieldname": "periodicity", "label": "Periodicity", "fieldtype": "Select",
     "options": PERIODICITIES, "default": "quarter", "reqd": 1},
    {"fieldname": "year", "label": "Year", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "period_number", "label": "Period Number", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "cumulative", "label": "Cumulative Total", "fieldtype": "Check",
     "default": 1, "reqd": 1},
    {"fieldname": "manual_differences", "label": "Manual Tax Differences",
     "fieldtype": "Check", "default": 1},
    {"fieldname": "variant", "label": "Variant", "fieldtype": "Select",
     "options": VARIANT_OPTIONS, "default": "declaration"},
]

COLUMNS = [
    {"fieldname": "section", "label": "Section", "fieldtype": "Data", "width": 160},
    {"fieldname": "line", "label": "Line", "fieldtype": "Data", "width": 80},
    {"fieldname": "indicator", "label": "Indicator", "fieldtype": "Data", "width": 360},
    {"fieldname": "amount", "label": "Amount", "fieldtype": "Currency", "width": 150},
]

# Groups in the order of the form: income, expenses, financial result,
# adjustments, taxable object, tax. Rows are filled by the calculation tasks.
SECTIONS = [
    {"id": "income", "label": "Income", "rows": []},
    {"id": "expenses", "label": "Expenses", "rows": []},
    {"id": "financial_result", "label": "Financial result", "rows": []},
    {"id": "adjustments", "label": "Adjustments", "rows": []},
    {"id": "taxable_object", "label": "Taxable object", "rows": []},
    {"id": "tax", "label": "Tax", "rows": []},
]
APPENDICES = [
    {"id": "differences", "label": "Tax differences", "rows": []},
    {"id": "depreciation", "label": "Depreciation", "rows": []},
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def get_variants():
    """Return the display variants of the report."""
    return deepcopy(VARIANTS)


def get_templates(variant="declaration"):
    """Return empty group templates; appendices only for the declaration."""
    templates = deepcopy(SECTIONS)
    if variant == "declaration":
        templates += deepcopy(APPENDICES)
    return templates
