"""PRD-014 report structure: Customer Orders Analysis.

PRD-175: parameters, selection and grouping of orders live in filters.py; indicators (PRD-176)
and variants, drill-down, checks (PRD-177) are not part of this module yet.
"""

from copy import deepcopy

import frappe
from frappe.utils import getdate, nowdate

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
        "label": "Counterparty",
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
        "options": "Customer Order State"
    },
    {
        "fieldname": "state_group",
        "label": "State Group",
        "fieldtype": "Select",
        "options": "\nopen\nin_progress\ncompleted\ncanceled"
    },
    {
        "fieldname": "operation_kind",
        "label": "Operation Kind",
        "fieldtype": "Select",
        "options": "\nsale\nwork_order"
    },
    {
        "fieldname": "item",
        "label": "Item",
        "fieldtype": "Link",
        "options": "Item"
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
        "options": "Customer Order",
        "width": 160
    },
    {
        "fieldname": "order_state",
        "label": "State",
        "fieldtype": "Link",
        "options": "Customer Order State",
        "width": 140
    },
    {
        "fieldname": "order_amount",
        "label": "Order Amount",
        "fieldtype": "Currency",
        "width": 130,
        "precision": 2
    },
    {
        "fieldname": "ordered_qty",
        "label": "Ordered Qty",
        "fieldtype": "Float",
        "width": 110,
        "precision": 3
    },
    {
        "fieldname": "shipped_qty",
        "label": "Shipped Qty",
        "fieldtype": "Float",
        "width": 110,
        "precision": 3
    },
    {
        "fieldname": "unshipped_qty",
        "label": "Remaining To Ship",
        "fieldtype": "Float",
        "width": 130,
        "precision": 3
    },
    {
        "fieldname": "shipped_percent",
        "label": "Shipped, %",
        "fieldtype": "Percent",
        "width": 100
    },
    {
        "fieldname": "shipped_amount",
        "label": "Shipped Amount",
        "fieldtype": "Currency",
        "width": 130,
        "precision": 2
    },
    {
        "fieldname": "paid_amount",
        "label": "Paid",
        "fieldtype": "Currency",
        "width": 120,
        "precision": 2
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
        "width": 120,
        "precision": 2
    },
    {
        "fieldname": "shipment_date",
        "label": "Shipment Date",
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

# Number formats of the columns: quantities `# ###,###`, amounts `# ###,##`, percents `0,0 %`.
DEFAULT_STATE_GROUPS = ("open", "in_progress")


def get_filters():
    """Return an independent copy of the filter definitions with the computed defaults."""
    filters = deepcopy(FILTERS)
    today = getdate(nowdate())
    for flt in filters:
        if flt["fieldname"] == "date_from":
            flt["default"] = today.replace(day=1).isoformat()
        elif flt["fieldname"] == "date_to":
            flt["default"] = today.isoformat()
        elif flt["fieldname"] == "order_state":
            flt["default"] = default_order_states()
    return filters


def default_order_states():
    """Customer Order State records of the groups `open` and `in_progress`."""
    return frappe.get_all("Customer Order State", filters={"state_group": ["in", list(DEFAULT_STATE_GROUPS)]}, pluck="name")


def get_columns():
    """Return an independent copy of the column definitions."""
    return deepcopy(COLUMNS)


def execute(filters=None):
    """Columns and the grouped orders; `grouping` of the filters picks the dimensions (default Counterparty → Order)."""
    from hivefirm.sales.report.customer_orders_analysis import filters as order_filters

    params = order_filters.normalize(filters)
    orders = order_filters.select_orders(params)
    return get_columns(), order_filters.group_orders(orders, (filters or {}).get("grouping"))
