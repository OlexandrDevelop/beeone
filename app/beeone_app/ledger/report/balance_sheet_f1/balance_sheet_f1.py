"""BUH-014 report structure of the financial statement F1 «Баланс».

The lines (BUH-151, BUH-152), the formulas (BUH-153...158) and the parameter
behavior (BUH-150) belong to the next tasks; this module defines the filter,
column and fixed-structure contract; BUH-154 returns the asset lines and
BUH-155 returns the liability lines with both columns.
"""

import datetime
import json
from copy import deepcopy

import frappe
from frappe import _
from frappe.utils import getdate, today

from beeone_app.ledger.data.f1_lines_asset import F1_ASSET_LINES
from beeone_app.ledger.data.f1_lines_liability import F1_LIABILITY_LINES
from beeone_app.ledger.data.f1_small_forms import FULL_FORM_TITLE, SMALL_FORM_ALWAYS_SHOWN, SMALL_FORM_NUMBERS
from beeone_app.ledger.enums import STATEMENT_FORM
from beeone_app.ledger.policy import ledger_enabled_on, policy_on
from beeone_app.ledger.report.balance_sheet_f1 import checks
from beeone_app.ledger.report.balance_sheet_f1.formulas import evaluate_columns, opening_date, parse_formula
from beeone_app.ledger.report.balance_sheet_f1.rounding import round_columns
from beeone_app.ledger.report import structure

REPORT = "Balance Sheet F1"

F1_LINES = F1_ASSET_LINES + F1_LIABILITY_LINES

UNITS = ["тис. грн", "грн"]
QUARTER_ENDS = ((3, 31), (6, 30), (9, 30), (12, 31))
NOT_QUARTER_END = "Звітна дата має бути кінцем кварталу"

# Fixed structure of the form; the user does not change it.
ASSET_SECTIONS = [
    "I Необоротні активи",
    "II Оборотні активи",
    "III Необоротні активи, утримувані для продажу, та групи вибуття",
]
LIABILITY_SECTIONS = [
    "I Власний капітал",
    "II Довгострокові зобов'язання і забезпечення",
    "III Поточні зобов'язання і забезпечення",
    "IV Зобов'язання, пов'язані з необоротними активами, утримуваними для продажу, та групами вибуття",
    "V Чиста вартість активів недержавного пенсійного фонду",
]

FILTERS = [
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization", "reqd": 1},
    {"fieldname": "report_date", "label": "Report Date", "fieldtype": "Date", "reqd": 1},
    {
        "fieldname": "statement_form",
        "label": "Statement Form",
        "fieldtype": "Select",
        "options": "\n".join(value for value, _label in STATEMENT_FORM),
        "reqd": 1,
    },
    {
        "fieldname": "unit",
        "label": "Unit",
        "fieldtype": "Select",
        "options": "\n".join(UNITS),
        "default": UNITS[0],
        "reqd": 1,
    },
]


def last_completed_quarter_end(today_date=None):
    """The end of the last quarter that is finished before the given day (today by default)."""
    day = getdate(today_date or today())
    for month, last_day in reversed(QUARTER_ENDS):
        candidate = datetime.date(day.year, month, last_day)
        if candidate < day:
            return candidate
    return datetime.date(day.year - 1, 12, 31)


def is_quarter_end(value):
    day = getdate(value)
    return (day.month, day.day) in QUARTER_ENDS


def get_filters():
    """Return an independent copy of the filter definitions with the default report date."""
    filters = deepcopy(FILTERS)
    filters[1]["default"] = str(last_completed_quarter_end())
    return filters


def get_columns(filters=None):
    """Columns of the form; amounts are whole numbers in «тис. грн» and 15,2 in «грн»."""
    filters = filters or {}
    amount = {"fieldtype": "Float", "width": 160}
    if filters.get("unit") == UNITS[1]:
        amount["precision"] = 2
    else:
        amount = {"fieldtype": "Int", "width": 160}
    return [
        {"fieldname": "line_name", "label": "Item", "fieldtype": "Data", "width": 420},
        {"fieldname": "line_code", "label": "Line Code", "fieldtype": "Data", "width": 90},
        {"fieldname": "opening", "label": "At Start of Reporting Year", **amount},
        {"fieldname": "closing", "label": "At End of Reporting Period", **amount},
    ]


def _allowed_organizations():
    """The organizations the session user may use (User Permission); None when not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    return [entry.get("doc") for entry in entries] if entries else None


def _default_organization():
    value = frappe.defaults.get_user_default("Organization")
    if not value:
        from beeone_app.company.settings import get_setting

        value = get_setting("default_organization")
    return value


def validate_filters(filters):
    """Apply the defaults and check the parameters."""
    if isinstance(filters.get("organization"), (list, tuple)):
        frappe.throw(_("Оберіть одну організацію"))
    if not filters.get("organization"):
        filters.organization = _default_organization()
    if not filters.get("organization"):
        frappe.throw(_("Оберіть організацію"))

    allowed = _allowed_organizations()
    if allowed is not None and filters.organization not in allowed:
        frappe.throw(_("Немає доступу до організації {0}").format(filters.organization), frappe.PermissionError)

    if not filters.get("report_date"):
        filters.report_date = str(last_completed_quarter_end())
    if not is_quarter_end(filters.report_date):
        frappe.throw(_(NOT_QUARTER_END))

    if not ledger_enabled_on(filters.organization, filters.report_date):
        frappe.throw(_("Організація {0} не веде бухоблік").format(filters.organization))

    if not filters.get("statement_form"):
        policy = policy_on(filters.organization, filters.report_date) or {}
        filters.statement_form = policy.get("statement_form") or STATEMENT_FORM[0][0]
    if not filters.get("unit"):
        filters.unit = UNITS[0]
    if filters.unit not in UNITS:
        frappe.throw(_("Невірна одиниця виміру"))


def get_report_structure(filters=None):
    """The tab «Структура» of the form: the lines stay as the blank has them (the only level is the line of the
    form); the resource is the amount, at the start of the year over the one at the end of the period."""
    return structure.form_structure(
        [("amount", "Amount", [("opening", "At Start of Reporting Year"), ("closing", "At End of Reporting Period")])]
    )


def execute(filters=None):
    filters = frappe._dict(filters or {})
    validate_filters(filters)
    exact = evaluate_columns(F1_LINES, filters.organization, filters.report_date)
    data = _rows(filters, exact)
    columns, data = structure.stack(
        get_columns(filters), data, get_report_structure(filters), structure.settings_of(REPORT), bold=False
    )
    messages = checks.run(exact, filters)
    if messages:
        return columns, data, checks.render_message(messages)
    return columns, data


@frappe.whitelist()
def get_checks(filters):
    """The messages of the checks (BUH-158) for the report parameters."""
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = frappe._dict(filters)
    validate_filters(filters)
    return checks.run(evaluate_columns(F1_LINES, filters.organization, filters.report_date), filters)


def _line_terms(code, lines_by_code, seen=None):
    """The account terms of a line formula, the references to other lines resolved, in the order of the formula."""
    seen = seen if seen is not None else set()
    if code in seen:
        return []
    seen.add(code)
    terms = []
    for term in parse_formula(lines_by_code[code][2]):
        if "ref" in term:
            terms.extend(_line_terms(term["ref"], lines_by_code, seen))
        elif "account" in term:
            terms.append(term)
    return terms


@frappe.whitelist()
def drill_filters(line, column, filters):
    """Filters of «Ledger Account Trial Balance» for the amount of a line: the accounts of the line formula on the column date.

    The expanded balance (РСД/РСК) is grouped by «Контрагенти» → «Договори». ``account`` is the first account,
    ``accounts`` all of them.
    """
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = frappe._dict(filters)
    if column not in ("opening", "closing"):
        frappe.throw(_("Невідома колонка {0}").format(column))
    by_code = {str(row[0]): row for row in F1_LINES}
    if str(line) not in by_code:
        frappe.throw(_("Невідомий рядок {0}").format(line))
    terms = _line_terms(str(line), by_code)
    accounts = list(dict.fromkeys(term["account"] for term in terms))
    expanded = any(term["func"] in ("РСД", "РСК") for term in terms)
    day = opening_date(filters.report_date) if column == "opening" else getdate(filters.report_date)
    return {
        "date_from": str(datetime.date(day.year, 1, 1)),
        "date_to": str(day),
        "organizations": [filters.organization],
        "account": accounts[0] if accounts else None,
        "accounts": accounts,
        "levels": ["counterparty", "contract"] if expanded else [],
    }


def _number(value, unit):
    return float(value) if unit == UNITS[1] else int(value)


def get_report_title(statement_form):
    """«Баланс (Звіт про фінансовий стан) — форма № 1-м» / «№ 1-мс»; the full form has no number suffix."""
    number = SMALL_FORM_NUMBERS.get(statement_form)
    title = _(FULL_FORM_TITLE)
    return f"{title} — {_('форма №')} {number}" if number else title


def _is_shown(statement_form, code, values):
    """Full form: every line. Small/micro: non-zero lines and the always shown totals and dividers."""
    if statement_form not in SMALL_FORM_NUMBERS or code in SMALL_FORM_ALWAYS_SHOWN:
        return True
    return bool(values[code]["opening"] or values[code]["closing"])


def get_data(filters):
    """Asset (BUH-151) and liability (BUH-152) lines of the catalog with both columns, in the unit (BUH-156).

    The small and micro forms (BUH-157) keep the codes and drop the zero lines.
    """
    return _rows(filters, evaluate_columns(F1_LINES, filters.organization, filters.report_date))


def _rows(filters, exact):
    values = round_columns(F1_LINES, exact, filters.unit)
    data = []
    for code, name, _formula, _section, _brackets in F1_LINES:
        if not _is_shown(filters.get("statement_form"), code, values):
            continue
        data.append(
            {
                "line_name": _(name),
                "line_code": code,
                "opening": _number(values[code]["opening"], filters.unit),
                "closing": _number(values[code]["closing"], filters.unit),
            }
        )
    return data
