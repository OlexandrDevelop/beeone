# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Currency Rate: automatic calculation from another currency (KOM-049).

Source of truth: docs/компанія/курси-валют.md (Хто пише; Курс — При зміні).
rate = base rate x (1 + markup / 100), rounded to 4 digits; multiplicity is the base one.
Chains are forbidden (KOM-033), so a derived record never starts a further calculation.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

DOCTYPE = "Currency Rate"
CALCULATED = "calculated"
MANUAL = "manual"
PRECISION = 4


def calculate_rate(base_rate, markup):
    return round(flt(base_rate) * (1 + flt(markup) / 100), PRECISION)


def _accounting_currency():
    from beeone_app.company.doctype.currency_rate.currency_rate_form import _accounting_currency as get

    return get()


def _dependents(base_currency):
    """Currencies calculated from base_currency (an empty base means the accounting currency)."""
    rows = frappe.get_all(
        "Currency",
        filters={"rate_method": CALCULATED, "deletion_mark": 0},
        fields=["name", "rate_base_currency", "rate_markup"],
        order_by="name asc",
    )
    accounting = None
    result = []
    for row in rows:
        base = row.rate_base_currency
        if not base:
            accounting = accounting or _accounting_currency()
            base = accounting
        if base == base_currency and row.name != base_currency:
            result.append(row)
    return result


def _write(currency, markup, day, base_rate, multiplicity):
    value = calculate_rate(base_rate, markup)
    name = frappe.db.get_value(DOCTYPE, {"currency": currency, "rate_date": day})
    if name:
        doc = frappe.get_doc(DOCTYPE, name)
        if flt(doc.rate) == value and int(doc.multiplicity or 1) == int(multiplicity or 1) and doc.source == MANUAL:
            return
    else:
        doc = frappe.new_doc(DOCTYPE)
        doc.currency = currency
        doc.rate_date = day
    doc.rate = value
    doc.multiplicity = int(multiplicity or 1)
    doc.source = MANUAL  # a derived record is not a download
    doc.loaded_at = None
    doc.flags.ignore_permissions = True
    doc.flags.hf_calculated_rate = True
    doc.save()


def recalculate_dependents(rate_doc):
    """Create or update the derived rates of the currencies calculated from rate_doc.currency, same date."""
    if not rate_doc.currency or not rate_doc.rate_date:
        return
    if rate_doc.flags.get("hf_calculated_rate"):
        return
    day = getdate(rate_doc.rate_date)
    for dep in _dependents(rate_doc.currency):
        _write(dep.name, dep.rate_markup, day, rate_doc.rate, rate_doc.multiplicity)


def remove_dependents(rate_doc):
    """Delete the derived records on the same date when the base record is deleted."""
    if not rate_doc.currency or not rate_doc.rate_date:
        return
    day = getdate(rate_doc.rate_date)
    for dep in _dependents(rate_doc.currency):
        name = frappe.db.get_value(DOCTYPE, {"currency": dep.name, "rate_date": day})
        if name:
            frappe.delete_doc(DOCTYPE, name, ignore_permissions=True, force=True)


@frappe.whitelist()
def recalculate_all(currency, date_from, date_to):
    """Recalculate the derived rates of a currency for a period (after a markup or base currency change)."""
    if not (frappe.has_permission(DOCTYPE, "write") or frappe.has_permission(DOCTYPE, "create")):
        frappe.throw(_("Недостатньо прав"), frappe.PermissionError)
    values = frappe.db.get_value(
        "Currency", currency, ["rate_method", "rate_base_currency", "rate_markup"], as_dict=True
    )
    if not values or values.rate_method != CALCULATED:
        frappe.throw(_("Курс валюти „{0}“ не розраховується від іншої валюти").format(currency))
    base = values.rate_base_currency or _accounting_currency()
    if not date_from or not date_to:
        frappe.throw(_("Вкажіть період"))
    start, end = getdate(date_from), getdate(date_to)
    if start > end:
        frappe.throw(_("Початок періоду пізніше за кінець"))
    rows = frappe.get_all(
        DOCTYPE,
        filters={"currency": base, "rate_date": ["between", [start, end]]},
        fields=["rate_date", "rate", "multiplicity"],
        order_by="rate_date asc",
    )
    for row in rows:
        _write(currency, values.rate_markup, getdate(row.rate_date), row.rate, row.multiplicity)
    return len(rows)
