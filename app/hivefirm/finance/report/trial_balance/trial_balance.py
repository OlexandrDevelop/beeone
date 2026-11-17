"""FIN-005 report structure: Trial Balance, management (1C: Отчет.ОборотноСальдоваяВедомость).

Defines filters, columns and variants only. Calculation (Management Totals for
whole months, Management Entry for edge days) belongs to FIN-341…FIN-344, the
parameter checks to FIN-340.
"""

import json
from copy import deepcopy
from pathlib import Path

import frappe
from frappe.utils import getdate, get_first_day, get_last_day, nowdate

SHOW_TURNOVER = "Обороти"
SHOW_BALANCE = "Тільки сальдо"
SHOW_BOTH = "Обороти і сальдо"

# (fieldname, label, precision, group of the "show" option it belongs to)
_AMOUNTS = [
    ("opening_debit", "Opening Debit", "opening"),
    ("opening_credit", "Opening Credit", "opening"),
    ("turnover_debit", "Turnover Debit", "turnover"),
    ("turnover_credit", "Turnover Credit", "turnover"),
    ("closing_debit", "Closing Debit", "closing"),
    ("closing_credit", "Closing Credit", "closing"),
]

VARIANTS = {
    "За рахунками": {"subconto_levels": "0"},
    "З субконто": {"subconto_levels": "1"},
    "По одному рахунку": {"account_required": 1, "subconto_levels": "3"},
    "Розрахунки з контрагентами": {"accounts": ["30", "31"], "grouping": ["counterparty", "contract"]},
}


def get_filters():
    """Return an independent copy of the report filter definitions."""
    path = Path(__file__).with_name("trial_balance.json")
    return deepcopy(json.loads(path.read_text(encoding="utf-8"))["filters"])


def get_default_filters(today=None):
    """Defaults of the parameters; period is the current month."""
    today = getdate(today or nowdate())
    return {
        "period_from": str(get_first_day(today)),
        "period_to": str(get_last_day(today)),
        "subconto_levels": "1",
        "show": SHOW_BOTH,
        "show_off_balance": 0,
        "only_with_movement": 0,
    }


def get_columns(filters=None):
    """Columns for the chosen `show` option: opening_*, turnover_*, closing_*, quantity, currency_amount."""
    show = (filters or {}).get("show") or SHOW_BOTH
    groups = {
        SHOW_TURNOVER: {"turnover"},
        SHOW_BALANCE: {"opening", "closing"},
    }.get(show, {"opening", "turnover", "closing"})
    columns = [
        {"fieldname": "account", "label": "Account", "fieldtype": "Link", "options": "Management Account", "width": 200},
        {"fieldname": "subconto", "label": "Subconto", "fieldtype": "Data", "width": 220},
    ]
    for fieldname, label, group in _AMOUNTS:
        if group in groups:
            columns.append({"fieldname": fieldname, "label": label, "fieldtype": "Currency", "precision": 2, "width": 130})
    if show == SHOW_BOTH:
        columns.append({"fieldname": "quantity", "label": "Quantity (Dr/Cr)", "fieldtype": "Float", "precision": 3, "width": 120})
        columns.append({"fieldname": "currency_amount", "label": "Currency Amount (Dr/Cr)", "fieldtype": "Float", "precision": 2, "width": 130})
    return columns


def execute(filters=None):
    """Return the column contract; rows are produced by FIN-341…FIN-344."""
    return get_columns(filters), []
