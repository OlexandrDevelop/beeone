# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Form behavior of the Planned Earnings record (ZAR-035): period, employee, earning kind, «Діє».

Source: docs/зарплата/планові-нарахування.md («Форма запису: поведінка полів»).
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_create

DOCTYPE = "Planned Earnings"
AMOUNT_METHODS = ("salary", "fixed", "hourly", "piecework")
PERCENT_METHODS = ("sales_percent", "percent_of_base")
AMOUNT_REQUIRED_METHODS = ("salary", "fixed", "hourly")
BASE_METHODS = ("fixed", "salary", "sales_percent", "percent_of_base")


def _context(doc):
    flags = getattr(doc, "flags", None) or {}
    return flags.get("create_context") or {}


def allowed_calc_methods():
    """Calculation methods a planned record may use; hourly and piecework depend on functional options."""
    from beeone_app.company.settings import is_enabled

    methods = [*BASE_METHODS, "ssc"]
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
        "name": ["!=", "ssc"],  # standard SSC is automatic; only a custom tariff needs a plan
        "earning_class": ["in", ["accrual", "deduction", "employer_contribution"]],
        "calc_method": ["in", allowed_calc_methods()],
    }


@choice(DOCTYPE, "cost_department", message="Підрозділ витрат має бути підрозділом")
def choose_cost_department(doc, row=None):
    return {"unit_type": "department", "deletion_mark": 0}


@choice(DOCTYPE, "business_line", message="Напрям діяльності позначено на видалення")
def choose_business_line(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "income_expense_item", message="Стаття „{значення}“ не є статтею витрат")
def choose_item(doc, row=None):
    return {"item_kind": "expense"}


def _several(doctype, filters):
    return frappe.db.count(doctype, filters) > 1


def read_only_fields(doc):
    """The employee is fixed when the form is opened from the employee form."""
    return ["employee"] if _context(doc).get("employee") else []


def visible_fields(doc):
    """Value fields shown for the calculation method of the chosen kind; none when the record is not active."""
    if not doc.get("is_active"):
        return set()
    return _value_fields(doc) | _expense_fields()


def _expense_fields():
    fields = set()
    if _several("Business Unit", {"unit_type": "department", "deletion_mark": 0}):
        fields.add("cost_department")
    if _several("Business Line", {"deletion_mark": 0}):
        fields.add("business_line")
    return fields


def _value_fields(doc):
    method = frappe.db.get_value("Earning Deduction Kind", doc.get("earning_kind"), "calc_method") if doc.get(
        "earning_kind"
    ) else None
    if method == "ssc":
        return set()  # tariff and base limits belong to the contribution kind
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
