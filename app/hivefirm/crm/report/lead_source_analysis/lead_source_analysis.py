"""CRM-013 report structure: Lead Source Analysis.

Data selection, grouping and totals belong to the behavior tasks;
this module defines the shared filter and column contract only.
"""

from copy import deepcopy


FILTERS = [
    {
        "fieldname": "date_from",
        "label": "Period From",
        "fieldtype": "Date",
        "reqd": 1
    },
    {
        "fieldname": "date_to",
        "label": "Period To",
        "fieldtype": "Date",
        "reqd": 1
    },
    {
        "fieldname": "organization",
        "label": "Organization",
        "fieldtype": "Link",
        "options": "Organization"
    },
    {
        "fieldname": "source",
        "label": "Source",
        "fieldtype": "MultiSelectList",
        "options": "Lead Source"
    },
    {
        "fieldname": "responsible",
        "label": "Responsible",
        "fieldtype": "Link",
        "options": "Employee"
    },
    {
        "fieldname": "sales_period_mode",
        "label": "Sales Period",
        "fieldtype": "Select",
        "options": "For report period\nSince conversion",
        "default": "Since conversion",
        "reqd": 1
    }
]

COLUMNS = [
    {
        "fieldname": "source",
        "label": "Source",
        "fieldtype": "Link",
        "options": "Lead Source",
        "width": 200
    },
    {
        "fieldname": "leads",
        "label": "Leads",
        "fieldtype": "Int",
        "width": 90
    },
    {
        "fieldname": "converted",
        "label": "Converted",
        "fieldtype": "Int",
        "width": 100
    },
    {
        "fieldname": "conversion",
        "label": "Conversion, %",
        "fieldtype": "Percent",
        "width": 110
    },
    {
        "fieldname": "lost",
        "label": "Lost",
        "fieldtype": "Int",
        "width": 90
    },
    {
        "fieldname": "new_customers",
        "label": "New Customers",
        "fieldtype": "Int",
        "width": 120
    },
    {
        "fieldname": "buyers",
        "label": "Buyers With Sales",
        "fieldtype": "Int",
        "width": 140
    },
    {
        "fieldname": "sales_amount",
        "label": "Sales",
        "fieldtype": "Currency",
        "width": 130
    },
    {
        "fieldname": "gross_profit",
        "label": "Gross Profit",
        "fieldtype": "Currency",
        "width": 130
    },
    {
        "fieldname": "avg_check",
        "label": "Average Check",
        "fieldtype": "Currency",
        "width": 130
    },
    {
        "fieldname": "acquisition_cost",
        "label": "Acquisition Cost",
        "fieldtype": "Currency",
        "width": 140
    },
    {
        "fieldname": "cost_per_customer",
        "label": "Cost Per Customer",
        "fieldtype": "Currency",
        "width": 140
    },
    {
        "fieldname": "roi",
        "label": "ROI, %",
        "fieldtype": "Percent",
        "width": 100
    }
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def execute(filters=None):
    """Return the column contract; rows are produced by the behavior tasks."""
    return get_columns(), []
