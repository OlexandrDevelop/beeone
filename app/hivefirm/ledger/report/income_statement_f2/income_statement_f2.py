"""Script Report «Income Statement F2» (BUH-015): skeleton; section I values BUH-164; sections II–III BUH-165, rounding BUH-166."""

import frappe
from frappe import _
from frappe.utils import add_years, getdate

ROLES = ("Бухгалтер", "Керівник")
UNITS = ["тис. грн", "грн"]
DEFAULT_UNIT = "тис. грн"
QUARTER_ENDS = {(3, 31): "I квартал", (6, 30): "півріччя", (9, 30): "9 місяців", (12, 31): "рік"}


def last_quarter_end(today=None):
    """The end of the last completed quarter."""
    today = getdate(today or frappe.utils.nowdate())
    month = 3 * ((today.month - 1) // 3)
    if month == 0:
        return getdate(f"{today.year - 1}-12-31")
    return frappe.utils.get_last_day(getdate(f"{today.year}-{month:02d}-01"))


def check_report_date(report_date):
    report_date = getdate(report_date)
    if (report_date.month, report_date.day) not in QUARTER_ENDS:
        frappe.throw(_("Звітна дата має бути кінцем кварталу"))
    return report_date


def period_label(report_date):
    """«I квартал 2026», «півріччя 2026», «9 місяців 2026», «рік 2026»."""
    report_date = check_report_date(report_date)
    return f"{QUARTER_ENDS[(report_date.month, report_date.day)]} {report_date.year}"


def period_range(report_date):
    """(current_from, current_to, previous_from, previous_to): from 1 January to the report date."""
    report_date = check_report_date(report_date)
    current_from = getdate(f"{report_date.year}-01-01")
    return current_from, report_date, add_years(current_from, -1), add_years(report_date, -1)


@frappe.whitelist()
def default_statement_form(organization, report_date):
    """The form from Ledger Policy of the organization on the report date."""
    from hivefirm.ledger.policy import policy_on

    policy = policy_on(organization, report_date)
    return policy.get("statement_form") if policy else None


def get_columns():
    return [
        {"fieldname": "line_name", "label": "Line Name", "fieldtype": "Data", "width": 420},
        {"fieldname": "line_code", "label": "Line Code", "fieldtype": "Data", "width": 90},
        {"fieldname": "current", "label": "Current Period", "fieldtype": "Float", "precision": 2, "width": 160},
        {"fieldname": "previous", "label": "Previous Year Period", "fieldtype": "Float", "precision": 2, "width": 160},
    ]


def validate_filters(filters):
    from hivefirm.ledger.enums import STATEMENT_FORM
    from hivefirm.ledger.policy import organizations_with_ledger

    for key in ("organization", "report_date"):
        if not filters.get(key):
            frappe.throw(_("Не заповнено параметр звіту: {0}").format(_(key)))
    report_date = check_report_date(filters.report_date)
    frappe.has_permission("Organization", "read", doc=filters.organization, throw=True)
    if filters.organization not in organizations_with_ledger(report_date):
        frappe.throw(_("Організація не веде бухоблік на звітну дату"))

    filters.unit = filters.get("unit") or DEFAULT_UNIT
    if filters.unit not in UNITS:
        frappe.throw(_("Невідома одиниця виміру: {0}").format(filters.unit))
    filters.statement_form = filters.get("statement_form") or default_statement_form(filters.organization, report_date)
    if filters.statement_form not in {code for code, _label in STATEMENT_FORM}:
        frappe.throw(_("Не визначено форму фінансової звітності"))
    return report_date


def section1_rows(organization, report_date):
    """Rows of section I: ``current`` is 01.01–report date, ``previous`` the same period of the previous year.

    The values are the net turnovers combined by the catalog formulas (rounded to 2 decimals, results from their
    components); expense and loss lines keep the positive value and are flagged ``brackets`` for presentation.
    """
    from hivefirm.ledger.data.f2_lines_section1 import F2_SECTION1_LINES
    from hivefirm.ledger.report.income_statement_f2.formulas import evaluate

    current_from, current_to, previous_from, previous_to = period_range(report_date)
    current = evaluate(F2_SECTION1_LINES, organization, current_from, current_to)
    previous = evaluate(F2_SECTION1_LINES, organization, previous_from, previous_to)
    return [
        {
            "line_name": _(name),
            "line_code": code,
            "current": current[code],
            "previous": previous[code],
            "brackets": 1 if brackets else 0,
        }
        for code, name, _formula, _section, brackets, _item in F2_SECTION1_LINES
    ]


def execute(filters=None):
    frappe.only_for(ROLES)
    filters = frappe._dict(filters or {})
    report_date = validate_filters(filters)
    data = []
    # small and micro forms (BUH-167), sections II–III (BUH-165); section IV (2600–2650) is never filled
    if filters.statement_form == "full":
        data = section1_rows(filters.organization, report_date)
    return get_columns(), data
