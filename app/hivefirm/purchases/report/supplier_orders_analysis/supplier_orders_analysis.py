"""ZAK-011 report structure: Supplier Orders Analysis.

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
        "fieldname": "counterparty",
        "label": "Supplier",
        "fieldtype": "MultiSelectList",
        "options": "Counterparty"
    },
    {
        "fieldname": "responsible",
        "label": "Responsible",
        "fieldtype": "Link",
        "options": "Employee"
    },
    {
        "fieldname": "order_state",
        "label": "State",
        "fieldtype": "MultiSelectList",
        "options": "Supplier Order State"
    },
    {
        "fieldname": "state_group",
        "label": "State Group",
        "fieldtype": "Select",
        "options": "\nopen\nin_progress\ncompleted\ncanceled"
    },
    {
        "fieldname": "item",
        "label": "Item",
        "fieldtype": "Link",
        "options": "Item"
    },
    {
        "fieldname": "receipt_warehouse",
        "label": "Receipt Warehouse",
        "fieldtype": "Link",
        "options": "Business Unit"
    },
    {
        "fieldname": "only_overdue",
        "label": "Only Overdue",
        "fieldtype": "Check",
        "default": 0
    },
    {
        "fieldname": "display_currency",
        "label": "Display Currency",
        "fieldtype": "Link",
        "options": "Currency"
    }
]

COLUMNS = [
    {
        "fieldname": "order",
        "label": "Order",
        "fieldtype": "Link",
        "options": "Supplier Order",
        "width": 160
    },
    {
        "fieldname": "order_state",
        "label": "State",
        "fieldtype": "Link",
        "options": "Supplier Order State",
        "width": 140
    },
    {
        "fieldname": "order_amount",
        "label": "Order Amount",
        "fieldtype": "Currency",
        "width": 130
    },
    {
        "fieldname": "ordered_qty",
        "label": "Ordered Qty",
        "fieldtype": "Float",
        "width": 110,
        "precision": 3
    },
    {
        "fieldname": "received_qty",
        "label": "Received Qty",
        "fieldtype": "Float",
        "width": 110,
        "precision": 3
    },
    {
        "fieldname": "unreceived_qty",
        "label": "Remaining To Receive",
        "fieldtype": "Float",
        "width": 130,
        "precision": 3
    },
    {
        "fieldname": "received_percent",
        "label": "Received, %",
        "fieldtype": "Percent",
        "width": 100
    },
    {
        "fieldname": "received_amount",
        "label": "Received Amount",
        "fieldtype": "Currency",
        "width": 130
    },
    {
        "fieldname": "paid_amount",
        "label": "Paid",
        "fieldtype": "Currency",
        "width": 120
    },
    {
        "fieldname": "paid_percent",
        "label": "Paid, %",
        "fieldtype": "Percent",
        "width": 90
    },
    {
        "fieldname": "unpaid_amount",
        "label": "To Pay",
        "fieldtype": "Currency",
        "width": 120
    },
    {
        "fieldname": "expected_date",
        "label": "Expected Date",
        "fieldtype": "Date",
        "width": 110
    },
    {
        "fieldname": "overdue_days",
        "label": "Overdue Days",
        "fieldtype": "Int",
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
