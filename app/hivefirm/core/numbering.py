# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Document numbers by docs/компанія/нумерація.md.

The platform stem puts the four-digit year of `Yearly` before the counter and compares the
platform spelling of the reset period; HiveFirm stores `never`/`yearly`/`monthly` and puts the
two-digit year (`YY`) or year and month (`YYMM`) into the number, so that the globally unique
`name` does not repeat after a reset: `ТД-26-00000125`.
"""

import frappe
from frappe.beeone import numbering as platform_numbering
from frappe.utils import cint, getdate

DEFAULT_DIGITS = 8
DEFAULT_RESET = "yearly"
DEFAULT_SEPARATOR = "-"


def period_part(reset: str, date=None) -> str:
    if reset == "yearly":
        return getdate(date).strftime("%y")
    if reset == "monthly":
        return getdate(date).strftime("%y%m")
    return ""


def name_for(doc, default_prefix: str) -> str:
    """The next number for a new document: its rule, or the default rule (`default_prefix`, 8 digits, yearly)."""
    setting = platform_numbering.get_setting_for(doc)
    if setting:
        prefix, digits = setting.prefix or "", cint(setting.digits) or DEFAULT_DIGITS
        scope, scope_chars = setting.scope or "", cint(setting.scope_chars)
        reset = (setting.reset or "never").lower()
        separator = setting.separator if setting.separator is not None else DEFAULT_SEPARATOR
        date = doc.get(setting.date_field) if setting.date_field else None
    else:
        prefix, digits, scope, scope_chars = default_prefix, DEFAULT_DIGITS, "", 0
        reset, separator, date = DEFAULT_RESET, DEFAULT_SEPARATOR, None
        if doc.meta.has_field("posting_date"):
            date = doc.get("posting_date")
    head = separator.join(
        part for part in (prefix, scope[:scope_chars], period_part(reset, date)) if part
    )
    # the platform counter takes the whole head as the prefix: the period is already in it
    return platform_numbering.next_name(
        head,
        digits,
        reset=platform_numbering.RESET_NEVER,
        separator=separator,
        ref_doctype=doc.doctype,
    )
