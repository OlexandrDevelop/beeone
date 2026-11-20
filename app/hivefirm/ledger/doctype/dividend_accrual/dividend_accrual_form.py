# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Dividend Accrual: «При зміні» of the rates and sums, the totals and the command «Розподілити суму» (BUH-232).

Source of truth: docs/бухоблік/нарахування-дивідендів.md (Поведінка полів; Підсумки документа; Алгоритми › А1).
"""

from decimal import Decimal

import frappe

from hivefirm.core.forms import on_change, totals
from hivefirm.ledger.doctype.dividend_accrual import dividend_accrual as logic

DOCTYPE = "Dividend Accrual"
TABLE = logic.TABLE
FOUNDER_FIELD = "founder"


def _day(doc):
    return doc.get("posting_date") or frappe.utils.today()


def _auto_rates(row):
    return getattr(row, "_auto_rates", None) if not isinstance(row, dict) else row.get("_auto_rates")


def _remember_auto_rates(row, rates):
    if isinstance(row, dict):
        row["_auto_rates"] = rates
    else:
        row._auto_rates = rates


def _saved_rates(doc, row):
    """A1 on the saved date and organization: what the row held while nobody changed it by hand."""
    name = doc.get("name")
    if not name or not frappe.db.exists(DOCTYPE, name):
        return None
    saved = frappe.db.get_value(DOCTYPE, name, ["organization", "posting_date"], as_dict=True)
    return logic.rates_for(saved.organization, saved.posting_date, row.get(FOUNDER_FIELD))


def _changed_by_hand(doc, row):
    current = (float(row.get("pit_rate") or 0), float(row.get("military_levy_rate") or 0))
    known = _auto_rates(row) or _saved_rates(doc, row)
    if known is None:
        known = logic.rates_for(doc.get("organization"), _day(doc), row.get(FOUNDER_FIELD))
    return current != (float(known[0]), float(known[1]))


def _apply_rates(doc, row):
    rates = logic.rates_for(doc.get("organization"), _day(doc), row.get(FOUNDER_FIELD))
    row.pit_rate, row.military_levy_rate = rates
    _remember_auto_rates(row, rates)
    logic.recalc_row(row)


def _reapply_rates(doc):
    """A change of the date or of the organization: the rates not changed by hand are set again."""
    for row in doc.get(TABLE) or []:
        if row.get(FOUNDER_FIELD) and not _changed_by_hand(doc, row):
            _apply_rates(doc, row)
    logic.recalc_totals(doc)


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    _reapply_rates(doc)


@on_change(DOCTYPE, "posting_time")
def on_change_posting_time(doc, row=None):
    _reapply_rates(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    _reapply_rates(doc)


@on_change(DOCTYPE, "founders.founder")
def on_change_founder(doc, row=None):
    if row is None:
        return
    _apply_rates(doc, row)
    logic.recalc_totals(doc)


@on_change(DOCTYPE, "founders.amount")
def on_change_amount(doc, row=None):
    if row is None:
        return
    logic.recalc_row(row)
    logic.recalc_totals(doc)


@on_change(DOCTYPE, "founders.pit_rate")
def on_change_pit_rate(doc, row=None):
    if row is None:
        return
    logic.recalc_row(row)
    logic.recalc_totals(doc)


@on_change(DOCTYPE, "founders.military_levy_rate")
def on_change_military_levy_rate(doc, row=None):
    if row is None:
        return
    logic.recalc_row(row)
    logic.recalc_totals(doc)


@totals(DOCTYPE)
def calc_dividend_accrual_totals(doc):
    logic.recalc_totals(doc)


def read_only_fields(doc):
    return {"name", "total_amount", f"{TABLE}.pit", f"{TABLE}.military_levy", f"{TABLE}.net"}


def read_only_cells(doc):
    """Rate columns of the rows of a legal entity are read-only (row indexes by column)."""
    rows = [
        row.get("idx")
        for row in doc.get(TABLE) or []
        if logic.founder_kind(row.get(FOUNDER_FIELD)) == logic.LEGAL_ENTITY
    ]
    return {f"{TABLE}.pit_rate": rows, f"{TABLE}.military_levy_rate": rows}


def _document(doc):
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    if isinstance(doc, dict):
        doc = frappe.get_doc(doc)
    return doc


def previous_founders(organization, day, exclude=None):
    """Founders with shares of the latest earlier document of the organization."""
    filters = {"organization": organization, "deletion_mark": 0, "docstatus": ["<", 2]}
    if day:
        filters["posting_date"] = ["<=", day]
    if exclude:
        filters["name"] = ["!=", exclude]
    found = frappe.get_all(
        DOCTYPE,
        filters=filters,
        pluck="name",
        order_by="posting_date desc, posting_time desc, creation desc",
        limit=1,
    )
    if not found:
        return []
    return frappe.get_all(
        "Dividend Accrual Founder",
        filters={"parent": found[0], "parenttype": DOCTYPE},
        fields=["founder", "share"],
        order_by="idx asc",
    )


@frappe.whitelist()
def distribute_amount(doc, amount):
    """«Розподілити суму»: rows are the founders with shares of the previous document of the organization.

    amount = round(sum × share / 100, 2); the last row takes the difference when the shares add up to 100.
    """
    doc = _document(doc)
    total = logic.money(amount)
    if total <= 0:
        frappe.throw(frappe._("Сума має бути більше нуля"))
    source = previous_founders(doc.get("organization"), doc.get("posting_date"), doc.get("name"))
    if not source:
        frappe.throw(frappe._("Немає попереднього документа організації з учасниками"))
    doc.set(TABLE, [])
    for entry in source:
        doc.append(TABLE, {FOUNDER_FIELD: entry.founder, "share": entry.share})
    rows = doc.get(TABLE)
    for row in rows:
        row.amount = float(logic.money(total * Decimal(str(row.share or 0)) / 100))
    if sum(Decimal(str(row.share or 0)) for row in rows) == 100:
        rest = total - sum((logic.money(row.amount) for row in rows[:-1]), Decimal(0))
        rows[-1].amount = float(rest)
    for row in rows:
        _apply_rates(doc, row)
    logic.recalc_totals(doc)
    return doc
