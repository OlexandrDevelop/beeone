# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Where a currency is used (KOM-034).

Source: docs/компанія/валюти.md (Позначка на видалення › Перевірки; Перевірки при записі).
"""

import frappe

CURRENCY = "Currency"
# (DocType, name in the "used by" list), in the order of the message
USAGE_OBJECTS = (
    ("Counterparty Contract", "договори"),
    ("Price Type", "види цін"),
    ("Cash Box", "каси"),
    ("Bank Account", "банківські рахунки"),
)


def _currency_fields(doctype):
    """Fieldnames of the Link fields to Currency, taken from the DocType metadata."""
    return [df.fieldname for df in frappe.get_meta(doctype).get("fields") if df.fieldtype == "Link" and df.options == CURRENCY]


def _count(doctype, currency):
    """Active (not marked for deletion) records of the DocType that refer to the currency."""
    if not frappe.db.exists("DocType", doctype) or not frappe.db.table_exists(doctype):
        return 0
    fields = _currency_fields(doctype)
    if not fields:
        return 0
    filters = {}
    if frappe.db.has_column(doctype, "deletion_mark"):
        filters["deletion_mark"] = 0
    or_filters = [[doctype, field, "=", currency] for field in fields]
    return len(frappe.get_all(doctype, filters=filters, or_filters=or_filters, pluck="name"))


def usage(currency):
    """[(object, count)] for active contracts, price types, cash boxes and bank accounts."""
    result = []
    for doctype, label in USAGE_OBJECTS:
        count = _count(doctype, currency)
        if count:
            result.append((label, count))
    return result


def is_used(currency):
    """Whether a Currency Rate record or any Link field of another record refers to the currency."""
    from frappe.model.rename_doc import get_link_fields

    for link in get_link_fields(CURRENCY):
        if link.issingle:
            continue
        filters = {link.fieldname: currency}
        if link.parent == CURRENCY:
            filters["name"] = ["!=", currency]
        if frappe.get_all(link.parent, filters=filters, limit=1):
            return True
    return False
