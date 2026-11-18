"""PDV-008 report structure: Tax Invoice Register (1C: Журнал-реєстр податкових накладних).

Defines filters, columns, groupings and variants of docs/пдв/звіт-реєстр-пн.md
only. Row selection, deadlines, "documents without tax invoice" rows and the
reconciliation with the VAT registers belong to the behavior tasks.
"""

import json
from copy import deepcopy
from pathlib import Path

from frappe.utils import get_first_day, get_last_day, nowdate

MAX_PERIOD_DAYS = 366

GROUPINGS = {
    "default": ["direction", "kind", "document"],
    "counterparty": ["counterparty", "document"],
    "status": ["erpn_status", "document"],
    "month": ["month", "document"],
}

VARIANTS = {
    "Issued Tax Invoices": {"direction": "issued", "grouping": "status"},
    "Received Tax Invoices (credit)": {
        "direction": "received", "date_kind": "registration_date", "grouping": "counterparty"},
    "Overdue Registrations": {"overdue_only": 1},
    "Documents Without Tax Invoice": {"show_missing": 1, "only_missing": 1},
}


def _definition():
    path = Path(__file__).with_name("tax_invoice_register.json")
    return json.loads(path.read_text(encoding="utf-8"))


def get_filters():
    """Return an independent copy of the filter definitions with period defaults."""
    filters = deepcopy(_definition()["filters"])
    today = nowdate()
    for row in filters:
        if row["fieldname"] == "date_from":
            row["default"] = str(get_first_day(today))
        elif row["fieldname"] == "date_to":
            row["default"] = str(get_last_day(today))
    return filters


def get_columns():
    """Return an independent copy of the column definitions."""
    return deepcopy(_definition()["columns"])


def execute(filters=None):
    return get_columns(), []
