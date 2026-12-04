# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Initial Bank Exchange Format records and the get_format accessor."""

import frappe

# (code, title, purpose_max_length, period_max_days)
FORMATS = [
    ("ibank2", "iBank2 (1C-вивантаження)", 160, 90),
    ("privat24", "Приват24 (AutoClient)", 160, 90),
    ("monobank", "Монобанк (API)", 160, 31),
]

# Defaults for codes without a record (e.g. generic): NBU purpose length, 90 days
DEFAULT_PURPOSE_MAX_LENGTH = 160
DEFAULT_PERIOD_MAX_DAYS = 90


def create_bank_exchange_formats():
    """Create the initial formats; existing records are left untouched."""
    for code, title, purpose_max_length, period_max_days in FORMATS:
        if frappe.db.exists("Bank Exchange Format", code):
            continue
        frappe.get_doc(
            {
                "doctype": "Bank Exchange Format",
                "code": code,
                "title": title,
                "purpose_max_length": purpose_max_length,
                "period_max_days": period_max_days,
            }
        ).insert(ignore_permissions=True)


def get_format(code):
    """Return {purpose_max_length, period_max_days} for the format code.

    A code without a record gets the defaults if it is a bank_statement_format
    value (generic); any other code raises KeyError.
    """
    row = frappe.db.get_value(
        "Bank Exchange Format",
        {"code": code},
        ["purpose_max_length", "period_max_days"],
        as_dict=True,
    )
    if row:
        return {
            "purpose_max_length": row.purpose_max_length,
            "period_max_days": row.period_max_days,
        }

    from beeone_app.money.enums import BANK_STATEMENT_FORMAT

    if code in {ident for ident, _label in BANK_STATEMENT_FORMAT}:
        return {
            "purpose_max_length": DEFAULT_PURPOSE_MAX_LENGTH,
            "period_max_days": DEFAULT_PERIOD_MAX_DAYS,
        }
    raise KeyError(code)
