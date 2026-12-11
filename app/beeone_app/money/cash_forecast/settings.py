"""Settings of the automatic forecast (doctype Cash Forecast Settings, docs/гроші/регулярний-платіж.md)."""

import frappe
from frappe.utils import cint

DOCTYPE = "Cash Forecast Settings"
DEFAULTS = {
    "use_salary": 1,
    "salary_day": 10,
    "advance_day": 25,
    "item_salary": None,
    "use_taxes": 1,
    "item_taxes": None,
    "use_loans": 1,
    "item_loans": None,
    "use_leases": 1,
    "lease_payment_day": 5,
    "item_leases": None,
    "use_recurring": 1,
    "use_customer_delays": 0,
    "max_delay_days": 90,
    "alert_enabled": 1,
    "alert_days": 30,
}


def get_settings():
    """The stored values over the defaults (a single doctype that was never saved has no rows).

    Singles are stored as text, so the Check/Int fields (those with an int default) are cast back to int:
    otherwise "0" is truthy and a day "5" never equals a date's day."""
    values = frappe._dict(DEFAULTS)
    if frappe.db.exists("DocType", DOCTYPE):
        for key, value in (frappe.db.get_singles_dict(DOCTYPE) or {}).items():
            if key in DEFAULTS and value not in (None, ""):
                values[key] = cint(value) if isinstance(DEFAULTS[key], int) else value
    return values
