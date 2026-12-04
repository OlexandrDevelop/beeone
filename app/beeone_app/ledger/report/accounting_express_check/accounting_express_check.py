# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-249: Script Report «Accounting Express Check» (Експрес-перевірка ведення обліку).

Source of truth: docs/бухоблік/звіт-експрес-перевірка.md. Read-only: the report writes nothing.
"""

import json

import frappe
from frappe import _
from frappe.utils import get_first_day, get_last_day, getdate, today

from beeone_app.ledger import express_check
from beeone_app.ledger.report import structure
from beeone_app.ledger.report.ledger_account_trial_balance import ledger_account_trial_balance as osv

REPORT = "Accounting Express Check"
ROLES = ("Головний бухгалтер", "Адміністратор")
# the tab «Структура»: the levels of the problems, as the report groups them by default
DIMENSIONS = (("severity", "Severity"), ("group", "Check Group"))

VARIANT_FULL = "Повна перевірка"
VARIANT_BEFORE_CLOSING = "Перед закриттям місяця"
VARIANTS = {
    VARIANT_FULL: express_check.GROUPS,
    VARIANT_BEFORE_CLOSING: (
        express_check.GROUP_DOCUMENTS,
        express_check.GROUP_BALANCE,
        express_check.GROUP_ASSETS,
        express_check.GROUP_PROVISIONS,
    ),
}

PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
NO_ORGANIZATION = "Не вказано організацію"
NO_LEDGER = "Організація {0} не веде бухгалтерський облік або недоступна"
NO_GROUPS = "Не вказано групи перевірок"
NO_GROUP = "Невідома група перевірок: {0}"
NO_ACCESS = "Немає доступу до звіту «Експрес-перевірка ведення обліку»"
EMPTY_RESULT = "Помилок не знайдено"


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


def defaults(on_date=None):
    day = getdate(on_date or today())
    return {
        "organization": osv._main_organization(),
        "date_from": get_first_day(day),
        "date_to": get_last_day(day),
        "check_groups": list(express_check.GROUPS),
    }


def prepare_filters(filters):
    filters = frappe._dict(filters or {})
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    groups = filters.check_groups
    if isinstance(groups, str):
        raw = groups.strip()
        groups = json.loads(raw) if raw.startswith("[") else [g.strip() for g in raw.split(",") if g.strip()]
    filters.check_groups = list(groups)
    return filters


def validate_filters(filters):
    if not filters.get("organization"):
        frappe.throw(_(NO_ORGANIZATION))
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))
    if filters.organization not in osv.organization_choices(filters.date_to):
        frappe.throw(_(NO_LEDGER).format(filters.organization))
    if not filters.check_groups:
        frappe.throw(_(NO_GROUPS))
    for group in filters.check_groups:
        if group not in express_check.GROUPS:
            frappe.throw(_(NO_GROUP).format(group))


@frappe.whitelist()
def get_group_choices(txt=""):
    check_access()
    return [{"value": g, "description": ""} for g in express_check.GROUPS if txt.lower() in _(g).lower() or txt.lower() in g.lower()]


@frappe.whitelist()
def get_variants():
    """Report variants: name -> check groups."""
    check_access()
    return {name: list(groups) for name, groups in VARIANTS.items()}


def get_report_structure(filters=None):
    """The tab «Структура»: severity and check group above the problems; no resources (the report has no numbers)."""
    return structure.declare(DIMENSIONS)


def execute(filters=None):
    check_access()
    filters = prepare_filters(filters)
    validate_filters(filters)
    settings = structure.settings_of(REPORT)
    filters._levels = structure.chosen_levels(get_report_structure(filters), settings)
    return get_columns(), get_data(filters)


def get_columns(filters=None):
    return [
        {"label": _("Severity"), "fieldname": "severity", "fieldtype": "Data", "width": 160},
        {"label": _("Problem"), "fieldname": "kind", "fieldtype": "Data", "width": 220},
        {"label": _("Description"), "fieldname": "message", "fieldtype": "Data", "width": 420},
        {
            "label": _("Reference"),
            "fieldname": "document",
            "fieldtype": "Dynamic Link",
            "options": "document_type",
            "width": 200,
        },
        {"label": _("Document Type"), "fieldname": "document_type", "fieldtype": "Data", "hidden": 1, "width": 0},
    ]


def get_data(filters):
    """Rows: severity -> check group -> problem, in a group by the document date."""
    problems = express_check.run_checks(
        filters.organization, filters.date_from, filters.date_to, set(filters.check_groups)
    )
    if not problems:
        return [{"severity": "", "kind": "", "message": _(EMPTY_RESULT), "indent": 0}]

    if filters.get("_levels"):
        return _grouped(problems, filters._levels)
    rows = []
    for severity in express_check.SEVERITIES:
        of_severity = [p for p in problems if p["severity"] == severity]
        if not of_severity:
            continue
        rows.append({"severity": f"{_(severity)} ({len(of_severity)})", "severity_level": severity, "indent": 0})
        for group in express_check.GROUPS:
            of_group = [p for p in of_severity if p["group"] == group]
            if not of_group:
                continue
            rows.append(
                {"severity": f"{_(severity)} ({len(of_group)})", "severity_level": severity, "kind": _(group), "indent": 1}
            )
            for problem in sorted(of_group, key=lambda p: (str(p.get("date") or ""), p["code"])):
                rows.append(
                    {
                        "severity": _(severity),
                        "severity_level": severity,
                        "kind": _(problem["code"]),
                        "message": problem.get("message"),
                        "document": problem.get("document"),
                        "document_type": problem.get("document_type"),
                        "indent": 2,
                    }
                )
    return rows


def _grouped(problems, levels):
    """The problems under the levels the user chose in the tab «Структура» (severity, check group, in their order)."""
    order = {
        "severity": {value: i for i, value in enumerate(express_check.SEVERITIES)},
        "group": {value: i for i, value in enumerate(express_check.GROUPS)},
    }
    rows = []

    def walk(part, depth):
        level = levels[depth]
        for value in sorted({p[level] for p in part}, key=lambda v: order[level].get(v, len(order[level]))):
            of_value = [p for p in part if p[level] == value]
            severity = of_value[0]["severity"]
            row = {"severity": f"{_(severity)} ({len(of_value)})", "severity_level": severity, "indent": depth}
            if level == "group":
                row["kind"] = _(value)
                if "severity" not in levels[:depth]:
                    row.update(severity=f"({len(of_value)})", severity_level=None)
            rows.append(row)
            if depth + 1 < len(levels):
                walk(of_value, depth + 1)
                continue
            for problem in sorted(of_value, key=lambda p: (str(p.get("date") or ""), p["code"])):
                rows.append(
                    {
                        "severity": _(problem["severity"]),
                        "severity_level": problem["severity"],
                        "kind": _(problem["code"]),
                        "message": problem.get("message"),
                        "document": problem.get("document"),
                        "document_type": problem.get("document_type"),
                        "indent": depth + 1,
                    }
                )

    walk(problems, 0)
    return rows
