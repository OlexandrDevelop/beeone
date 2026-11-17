# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Form behavior of the Planned Earnings record (ZAR-035): period, employee, earning kind, «Діє».

Source: docs/зарплата/планові-нарахування.md («Форма запису: поведінка полів»).
"""

import frappe

from hivefirm.core.choice import choice
from hivefirm.core.forms import on_change, on_create

DOCTYPE = "Planned Earnings"
AMOUNT_METHODS = ("salary", "fixed", "hourly", "piecework")
PERCENT_METHODS = ("sales_percent", "percent_of_base")
BASE_METHODS = ("fixed", "salary", "sales_percent", "percent_of_base")


def _context(doc):
    flags = getattr(doc, "flags", None) or {}
    return flags.get("create_context") or {}


def allowed_calc_methods():
    """Calculation methods a planned record may use; hourly and piecework depend on functional options."""
    from hivefirm.company.settings import is_enabled

    methods = list(BASE_METHODS)
    if is_enabled("use_time_tracking"):
        methods.append("hourly")
    if is_enabled("use_piecework"):
        methods.append("piecework")
    return methods


@on_create(DOCTYPE)
def fill_new_record(doc):
    context = _context(doc)
    doc.is_active = 1
    if context.get("employee"):
        doc.employee = context["employee"]
    if context.get("effective_date"):
        doc.period = context["effective_date"]
    else:
        doc.period = frappe.utils.get_first_day(frappe.utils.nowdate())


@choice(DOCTYPE, "earning_kind", message="Вид „{значення}“ не може бути плановим нарахуванням")
def choose_kind(doc, row=None):
    return {
        "earning_class": ["in", ["accrual", "deduction"]],
        "calc_method": ["in", allowed_calc_methods()],
    }


def read_only_fields(doc):
    """The employee is fixed when the form is opened from the employee form."""
    return ["employee"] if _context(doc).get("employee") else []


def visible_fields(doc):
    """Value fields shown for the calculation method of the chosen kind; none when the record is not active."""
    if not doc.get("is_active"):
        return set()
    method = frappe.db.get_value("Earning Deduction Kind", doc.get("earning_kind"), "calc_method") if doc.get(
        "earning_kind"
    ) else None
    if method in AMOUNT_METHODS:
        return {"amount"}
    if method in PERCENT_METHODS:
        return {"percent"}
    return {"amount", "percent"}


def clear_hidden_values(doc):
    visible = visible_fields(doc)
    if "amount" not in visible:
        doc.amount = 0
    if "percent" not in visible:
        doc.percent = 0


@on_change(DOCTYPE, "earning_kind")
def change_kind(doc, row=None):
    clear_hidden_values(doc)


@on_change(DOCTYPE, "is_active")
def change_active(doc, row=None):
    clear_hidden_values(doc)
