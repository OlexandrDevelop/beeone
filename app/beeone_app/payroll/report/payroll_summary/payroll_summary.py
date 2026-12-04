"""Script Report «Payroll Summary» (ZAR-091): skeleton with parameters, grouping, variants and rights;
ZAR-092: behaviour of the parameters (they check and narrow one another).

Source: docs/зарплата/звіт-зведення-нарахувань.md. Register reading, figures and totals: ZAR-093 (payroll_summary_data.py); variants: ZAR-094 (variants.py); presentation (drill-down, tones, header, export): ZAR-095.
"""

import frappe
from frappe import _
from frappe.utils import add_months, get_first_day, get_last_day, getdate, nowdate

VIEW_RIGHT = "Бачити зарплату"
REPORT_ROLES = ("Бухгалтер", "Керівник")

SOURCES = ("Payroll Register", "Payroll Settlements", "Planned Earnings")
EARNING_CLASSES = ("accrual", "deduction", "employer_contribution")

# grouping dimensions the user may put in any order (the document: Вид → Підрозділ, plus business line and order)
DIMENSIONS = ("department", "employee", "earning_kind", "business_line", "production_order", "registrar")
DEFAULT_GROUP_BY = ("department", "employee", "earning_kind")

BY_DEPARTMENTS = "Фонд оплати праці по підрозділах"
BY_EMPLOYEES = "Зведення по співробітниках"
TAXES = "Податки з зарплати"
PLAN_FACT = "План-факт фонду оплати праці"
DEFAULT_VARIANT = BY_DEPARTMENTS

# `months` — the columns of the months of the period
VARIANTS = {
    BY_DEPARTMENTS: {
        "group_by": ["department", "earning_kind"],
        "columns": ["months", "accrued", "employer_contribution", "total_cost"],
    },
    BY_EMPLOYEES: {"group_by": ["employee", "earning_kind"], "columns": ["accrued", "withheld", "net"]},
    TAXES: {"group_by": ["earning_kind"], "columns": ["months", "withheld", "employer_contribution"], "taxes_only": True},
    PLAN_FACT: {
        "group_by": ["department"],
        "columns": ["planned", "accrued", "plan_deviation"],
        "filters": {"compare_planned": 1},
    },
}

# plan_deviation highlight thresholds, % (the document: constants of the report)
DEVIATION_YELLOW = 10
DEVIATION_RED = 20
# the names of the constants in the spec of the report
payroll_summary_tolerance_warn = DEVIATION_YELLOW
payroll_summary_tolerance_bad = DEVIATION_RED

YELLOW = "#fff3b0"
RED = "#a50e0e"


def default_period(today=None):
    """The current year up to the end of the previous month (January: the month itself, so the period is not empty)."""
    today = getdate(today or nowdate())
    end = get_last_day(add_months(today, -1)) if today.month > 1 else get_last_day(today)
    return [str(today.replace(month=1, day=1)), str(end)]


def default_organization():
    """The main organization of the user (User Default), else the default organization setting."""
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    from beeone_app.company.settings import get_setting

    return get_setting("default_organization")


def check_access():
    """The report opens only with the right «Бачити зарплату» (and one of the report roles)."""
    roles = set(frappe.get_roles())
    if "Administrator" in roles:
        return
    if VIEW_RIGHT not in roles or not roles.intersection(REPORT_ROLES):
        frappe.throw(_("Недостатньо прав для перегляду зарплати"), frappe.PermissionError)


def period_bounds(filters):
    """(first day of the first month, last day of the last month) of the `period`; `to` ≥ `from`."""
    period = filters.get("period")
    if isinstance(period, str):
        period = frappe.parse_json(period) if period.startswith("[") else period.split(",")
    if not period or len(period) != 2 or not all(period):
        frappe.throw(_("Вкажіть період"))
    start, end = getdate(period[0]), getdate(period[1])
    if end < start:
        frappe.throw(_("Кінець періоду раніше за початок"))
    return get_first_day(start), get_last_day(end)


def parse_list(value):
    """A multiple value (list, JSON list or comma-separated text) as a list without blanks."""
    if not value:
        return []
    if isinstance(value, str):
        value = frappe.parse_json(value) if value.startswith("[") else value.split(",")
    return [str(item).strip() for item in value if item and str(item).strip()]


def normalize_period(filters):
    """`period` as [first day of the first month, last day of the last month]; empty → the default period."""
    if not filters.get("period"):
        filters["period"] = default_period()
    start, end = period_bounds(filters)
    filters["period"] = [str(start), str(end)]
    return filters["period"]


def production_enabled():
    from beeone_app.company.settings import is_enabled

    return bool(is_enabled("use_production"))


def classes_of(filters):
    """The selected classes (all three when none is chosen); an unknown class is an error."""
    classes = parse_list(filters.get("earning_class")) or list(EARNING_CLASSES)
    unknown = [name for name in classes if name not in EARNING_CLASSES]
    if unknown:
        frappe.throw(_("Невідомий клас нарахування / утримання: {0}").format(", ".join(unknown)))
    return classes


def kinds_in_classes(kinds, classes):
    """The kinds that belong to the selected classes; the others are dropped from the choice."""
    if not kinds:
        return []
    found = frappe.get_all(
        "Earning Deduction Kind", filters={"name": ["in", kinds], "earning_class": ["in", classes]}, pluck="name"
    )
    return [kind for kind in kinds if kind in set(found)]


def check_department(department):
    if frappe.db.get_value("Business Unit", department, "unit_type") != "department":
        frappe.throw(_("Підрозділ {0} має бути типу «Підрозділ»").format(department))


def check_employee(employee, organization):
    if organization and frappe.db.get_value("Employee", employee, "organization") != organization:
        frappe.throw(_("Співробітник {0} не належить організації {1}").format(employee, organization))


def normalize_filters(filters):
    """The checked and narrowed filters: month bounds of the period, kinds inside the classes, the dependent
    parameters of the organization, `production_order` only with `use_production`."""
    filters = frappe._dict(frappe.parse_json(filters) if isinstance(filters, str) else filters or {})
    from beeone_app.payroll.report.payroll_summary import variants

    normalize_period(filters)
    filters["earning_class"] = classes_of(filters)
    filters["earning_kind"] = kinds_in_classes(parse_list(filters.get("earning_kind")), filters["earning_class"])
    if filters.get("department"):
        check_department(filters["department"])
    if filters.get("employee"):
        check_employee(filters["employee"], filters.get("organization"))
    if not production_enabled():
        filters["production_order"] = None
    variants.apply(filters)
    filters["compare_planned"] = 1 if frappe.utils.cint(filters.get("compare_planned")) else 0
    return filters


def register_conditions(filters):
    """(SQL conditions, values) over the Payroll Register for the normalized filters (the figures: payroll_summary_data.py, ZAR-093)."""
    record_kinds = {"accrual": "accrued", "deduction": "withheld", "employer_contribution": "employer_contribution"}
    start, end = filters["period"]
    conditions = ["pr.pay_period >= %(start)s", "pr.pay_period <= %(end)s", "pr.record_kind in %(record_kinds)s"]
    values = {"start": start, "end": end, "record_kinds": [record_kinds[name] for name in filters["earning_class"]]}
    for field in ("organization", "department", "employee", "business_line", "production_order"):
        if filters.get(field):
            conditions.append(f"pr.{field} = %({field})s")
            values[field] = filters[field]
    if filters.get("earning_kind"):
        conditions.append("pr.earning_kind in %(kinds)s")
        values["kinds"] = filters["earning_kind"]
    return conditions, values


@frappe.whitelist()
def params_state(filters=None):
    """Availability and choice limits of the parameters for the filter panel."""
    check_access()
    filters = frappe._dict(frappe.parse_json(filters) if isinstance(filters, str) else filters or {})
    classes = [name for name in parse_list(filters.get("earning_class")) if name in EARNING_CLASSES] or list(
        EARNING_CLASSES
    )
    return {
        "production_order": {"hidden": 0 if production_enabled() else 1},
        "earning_kind": {"classes": classes},
        "department": {"unit_type": "department"},
        "employee": {"organization": filters.get("organization") or None},
    }


@frappe.whitelist()
def on_organization_change(filters=None):
    """A change of `organization` clears `department` and `employee`."""
    return {"department": None, "employee": None}


@frappe.whitelist()
def earning_kind_query(doctype, txt, searchfield, start, page_len, filters):
    """The choice of `earning_kind` inside the selected classes."""
    classes = parse_list((filters or {}).get("earning_class")) or list(EARNING_CLASSES)
    return frappe.get_all(
        "Earning Deduction Kind",
        filters={"earning_class": ["in", classes], "name": ["like", f"%{txt}%"]},
        fields=["name"],
        as_list=True,
        limit_start=start,
        limit_page_length=page_len,
    )


def get_columns(filters=None):
    """Columns of the grouping dimensions and the figures; the months are columns unless `collapse_months` is set."""
    from beeone_app.payroll.report.payroll_summary import payroll_summary_data as data

    from beeone_app.payroll.report.payroll_summary import variants

    filters = variants.apply(frappe._dict(frappe.parse_json(filters) if isinstance(filters, str) else filters or {}))
    months = data.months_of(filters) if filters.get("period") else []
    columns = data.columns_for(
        filters, data.group_by_of(filters), months, bool(frappe.utils.cint(filters.get("collapse_months")))
    )
    return variants.visible_columns(filters, columns)


def check_summary(filters=None):
    """Control ratios of the report with the registers and the Ledger (see payroll_summary_data.check_summary)."""
    from beeone_app.payroll.report.payroll_summary import payroll_summary_data as data

    check_access()
    filters = normalize_filters(filters)
    return data.check_summary(filters, *register_conditions(filters))


REPORT = "Payroll Summary"


def get_report_structure(filters=None):
    """The tab «Структура»: the grouping dimensions in the user's order (the grouping of the variant by default,
    department → kind); the resources are accrued over withheld, the employer contribution over the total cost, the
    paid over the debt at the end and the plan over its deviation."""
    from beeone_app.ledger.report import structure
    from beeone_app.payroll.report.payroll_summary import payroll_summary_data as data

    filters = _filters(filters)
    variant = VARIANTS.get(filters.get("variant") or DEFAULT_VARIANT) or VARIANTS[DEFAULT_VARIANT]
    return structure.declare(
        [(name, data.DIMENSION_COLUMNS[name][0]) for name in DIMENSIONS],
        list(variant["group_by"]),
        [
            ("amounts", "Accrued / Withheld", (("accrued", "Accrued"), ("withheld", "Withheld"))),
            ("cost", "Personnel Cost", (("employer_contribution", "Employer Contribution"), ("total_cost", "Total Personnel Cost"))),
            ("settlements", "Paid / Debt", (("paid", "Paid"), ("balance_close", "Debt At End"))),
            ("plan", "Plan", (("planned", "Planned"), ("plan_deviation", "Plan Deviation"))),
        ],
    )


def apply_structure(filters, settings):
    """The levels the user chose replace the grouping of the variant; a `group_by` given in the parameters stays."""
    from beeone_app.ledger.report import structure

    if parse_list(filters.get("group_by")):
        return filters
    levels = structure.chosen_levels(get_report_structure(filters), settings)
    if levels:
        filters["group_by"] = levels
    return filters


def execute(filters=None):
    """The report with the tab «Структура» of the user: the levels and the resources «one under another»."""
    from beeone_app.ledger.report import structure

    settings = structure.settings_of(REPORT)
    columns, rows = report_rows(filters, settings)
    return structure.stack(columns, rows, get_report_structure(filters), settings)


def report_rows(filters=None, settings=None):
    """(columns, data): the figures of the registers grouped by `group_by` (the variant sets the grouping and the columns)."""
    from beeone_app.ledger.report import structure
    from beeone_app.payroll.report.payroll_summary import payroll_summary_data as data
    from beeone_app.payroll.report.payroll_summary import variants

    check_access()
    filters = apply_structure(_filters(filters), settings or structure.settings_of(REPORT))
    filters = normalize_filters(filters)
    conditions, values = register_conditions(filters)
    columns, rows = data.summary(filters, conditions, values)
    columns, rows = variants.finish(filters, columns, rows, conditions, values)
    return columns, mark_rows(filters, rows)


# --- presentation (ZAR-095) -----------------------------------------------------------------------------------


def deviation_tone(planned, deviation):
    """`yellow` when |deviation| is over 10 % of `planned`, `red` over 20 %; None up to 10 % and for `planned` = 0."""
    from decimal import Decimal

    planned, deviation = Decimal(str(planned or 0)), Decimal(str(deviation or 0))
    if not planned:
        return None
    share = abs(deviation) * 100 / abs(planned)
    if share > payroll_summary_tolerance_bad:
        return "red"
    if share > payroll_summary_tolerance_warn:
        return "yellow"
    return None


def row_tones(row):
    """{fieldname: tone} of a row: negative figures `negative`, `plan_deviation` (total and by month) `yellow` / `red`."""
    tones = {}
    for name, value in row.items():
        if name in ("indent", "is_group", "is_total") or isinstance(value, (str, bool, dict)) or value is None:
            continue
        if value < 0:
            tones[name] = "negative"
    for name in row:
        if name != "plan_deviation" and not name.startswith("plan_deviation_"):
            continue
        suffix = name[len("plan_deviation") :]
        tone = deviation_tone(row.get("planned" + suffix), row.get(name))
        if tone:
            tones[name] = tone
    return tones


def mark_rows(filters, rows):
    """Add to each row `tones`, `bold` (group and grand totals) and `drill` (the dimensions the row stands for)."""
    from beeone_app.payroll.report.payroll_summary import payroll_summary_data as data

    group_by = data.group_by_of(filters)
    for row in rows:
        row["tones"] = row_tones(row)
        row["bold"] = 1 if row.get("is_total") or row.get("is_group") else 0
        # the document of a row («Документ-реєстратор») is opened by `bo_document`, the drill-down does not take it
        row["drill"] = {name: row.get(name) for name in group_by if row.get(name) and name != data.REGISTRAR}
    return rows


def _filters(filters):
    return frappe._dict(frappe.parse_json(filters) if isinstance(filters, str) else filters or {})


def month_of_column(column, filters):
    """(first day, last day) of the month a column such as `accrued_2026_03` stands for; the whole period otherwise."""
    suffix = (column or "")[-7:]
    if len(suffix) == 7 and suffix[4] == "_" and suffix[:4].isdigit() and suffix[5:].isdigit():
        first = getdate(f"{suffix[:4]}-{suffix[5:]}-01")
        return str(first), str(get_last_day(first))
    start, end = period_bounds(filters)
    return str(start), str(end)


@frappe.whitelist()
def drilldown(row=None, column=None, filters=None):
    """The route of a click: on an employee row without a kind (and without a figure to list) the Payslip of the
    month; on a sum the list of Payroll Accrual documents by the organization, month, department, employee and kind."""
    check_access()
    row, filters = _filters(row), normalize_filters(filters)
    drill = row.get("drill") or {}
    start, end = month_of_column(column, filters)
    employee, kind = drill.get("employee"), drill.get("earning_kind")
    if employee and not kind and column in (None, "", "employee"):
        return ["Report", "Payslip", {"pay_period": str(get_first_day(getdate(start))), "employee": employee,
                                      "organization": filters.get("organization")}]
    conditions = {"pay_period": ["between", [start, end]], "registrar_type": "Payroll Accrual"}
    for field in ("organization", "department", "employee", "earning_kind"):
        value = drill.get(field) or filters.get(field)
        if field == "earning_kind" and isinstance(value, list):
            value = ["in", value] if value else None
        if value:
            conditions[field] = value
    for field in ("department", "organization"):
        if filters.get(field) and not drill.get(field):
            conditions[field] = filters[field]
    names = frappe.get_all("Payroll Register", filters=conditions, pluck="registrar", distinct=True, ignore_permissions=True)
    return ["List", "Payroll Accrual", {"name": ["in", names or [""]]}]


def header(filters):
    """Title, period, organization and the filters in force."""
    filters = _filters(filters)
    start, end = period_bounds(filters) if filters.get("period") else default_period()
    lines = [f"{_('Період')}: {start} – {end}"]
    if filters.get("organization"):
        lines.append(f"{_('Організація')}: {filters['organization']}")
    for field, label in (("department", "Підрозділ"), ("employee", "Співробітник"), ("business_line", "Напрям діяльності"),
                         ("production_order", "Замовлення на виробництво")):
        if filters.get(field):
            lines.append(f"{_(label)}: {filters[field]}")
    kinds = parse_list(filters.get("earning_kind"))
    if kinds:
        lines.append(f"{_('Вид нарахування / утримання')}: {', '.join(kinds)}")
    classes = parse_list(filters.get("earning_class"))
    if classes and set(classes) != set(EARNING_CLASSES):
        lines.append(f"{_('Клас')}: {', '.join(classes)}")
    if filters.get("variant"):
        lines.append(f"{_('Варіант')}: {_(filters['variant'])}")
    return {"title": _("Зведення нарахувань"), "lines": lines}


@frappe.whitelist()
def get_header(filters=None):
    check_access()
    return header(filters)


def table_model(filters):
    """Table model of `frappe.beeone.report_export`: the rows as the screen shows them (bold totals, tones)."""
    filters = _filters(filters)
    columns, data = report_rows(filters)
    head = header(filters)
    rows = []
    for row in data:
        style = {}
        for name, tone in row.get("tones", {}).items():
            style[name] = {"color": RED} if tone in ("negative", "red") else {"background": YELLOW}
            if tone == "red":
                style[name] = {"color": "#ffffff", "background": RED}
        rows.append(
            {
                "kind": "total" if row.get("is_total") else "group",
                "level": row.get("indent") or 0,
                "bold": bool(row.get("bold")),
                "cells": {c["fieldname"]: row.get(c["fieldname"]) for c in columns},
                "format": style,
            }
        )
    kinds = {"Currency": "money", "Float": "qty"}
    return {
        "title": head["title"],
        "lines": head["lines"],
        "columns": [
            {"key": c["fieldname"], "label": _(c["label"]), "kind": kinds.get(c.get("fieldtype"), "label")}
            for c in columns
        ],
        "rows": rows,
    }


@frappe.whitelist()
def export_file(filters=None, file_type="xlsx"):
    """Excel/PDF file of the report as the screen shows it."""
    from frappe.beeone import report_export as export

    check_access()
    table = table_model(filters)
    content = export.to_pdf(table) if file_type == "pdf" else export.to_xlsx(table)
    frappe.response["filename"] = f"payroll_summary.{'pdf' if file_type == 'pdf' else 'xlsx'}"
    frappe.response["filecontent"] = content
    frappe.response["type"] = "binary"
