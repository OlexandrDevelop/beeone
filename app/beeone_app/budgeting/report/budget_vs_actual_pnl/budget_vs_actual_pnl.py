"""BUD-012 report structure: Budget vs Actual P&L.

Source of truth: docs/бюджетування/звіт-план-факт-доходів.md. Defines the filter and
column contract and the server checks of the parameters; the calculation of the rows,
variants and drill-down belong to later tasks, so execute returns no rows.
"""

from copy import deepcopy

import frappe
from frappe import _
from frappe.utils import getdate

REF_DOCTYPE = "Budget Register"
ROLES = ("Економіст", "Фінансовий директор", "Керівник")
FACT_BASIS = ("accrual", "cash")
PERIODICITY = ("scenario_step", "year", "none")
DEVIATION_VIEW = ("amount", "percent", "both")

FILTERS = [
    {"fieldname": "period_from", "label": "Period From", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "period_to", "label": "Period To", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization"},
    {"fieldname": "scenario", "label": "Planning Scenario", "fieldtype": "Link", "options": "Planning Scenario", "reqd": 1},
    {"fieldname": "department", "label": "Department", "fieldtype": "Link", "options": "Business Unit"},
    {"fieldname": "business_line", "label": "Business Line", "fieldtype": "Link", "options": "Business Line"},
    {"fieldname": "income_expense_item", "label": "Income and Expense Item", "fieldtype": "Link", "options": "Income Expense Item"},
    {"fieldname": "fact_basis", "label": "Fact Basis", "fieldtype": "Select", "options": "\n".join(FACT_BASIS), "default": "accrual", "reqd": 1},
    {"fieldname": "periodicity", "label": "Periodicity", "fieldtype": "Select", "options": "\n".join(PERIODICITY), "default": "scenario_step", "reqd": 1},
    {"fieldname": "deviation_view", "label": "Show Deviation In", "fieldtype": "Select", "options": "\n".join(DEVIATION_VIEW), "default": "both", "reqd": 1},
    {"fieldname": "threshold_percent", "label": "Only Deviation Above, %", "fieldtype": "Float", "precision": 2},
]

COLUMNS = [
    {"fieldname": "item", "label": "Income and Expense Item", "fieldtype": "Link", "options": "Income Expense Item", "width": 240},
    {"fieldname": "plan", "label": "Plan", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "actual", "label": "Actual", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "deviation", "label": "Deviation", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "deviation_percent", "label": "Deviation, %", "fieldtype": "Percent", "precision": 1, "width": 120},
    {"fieldname": "fulfillment", "label": "Fulfillment, %", "fieldtype": "Percent", "precision": 1, "width": 120},
    {"fieldname": "plan_cumulative", "label": "Cumulative Plan", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "actual_cumulative", "label": "Cumulative Actual", "fieldtype": "Currency", "precision": 2, "width": 140},
]


def get_filters():
    """Return an independent copy of the filter definitions."""
    return deepcopy(FILTERS)


def get_columns(filters=None):
    """Return an independent copy of the column definitions."""
    return deepcopy(COLUMNS)


def get_default_filters(today=None):
    """Defaults: the current year, fact by accrual, periodicity by the scenario step."""
    today = getdate(today or frappe.utils.nowdate())
    return {
        "period_from": str(today.replace(month=1, day=1)),
        "period_to": str(today.replace(month=12, day=31)),
        "fact_basis": "accrual",
        "periodicity": "scenario_step",
        "deviation_view": "both",
    }


def _check_access():
    if frappe.session.user == "Administrator":
        return
    if not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_("Not permitted"), frappe.PermissionError)


def validate_filters(filters):
    """Server checks of the parameters."""
    if not filters.get("period_from") or not filters.get("period_to"):
        frappe.throw(_("Вкажіть період звіту"))

    if getdate(filters.period_from) > getdate(filters.period_to):
        frappe.throw(_("Дата початку періоду пізніша за дату кінця"))

    if not filters.get("scenario"):
        frappe.throw(_("Вкажіть сценарій планування"))

    organization = filters.get("organization")
    if organization and not frappe.has_permission("Organization", "read", doc=organization):
        frappe.throw(_("Організація недоступна"))

    fact_basis = filters.get("fact_basis") or FACT_BASIS[0]
    if fact_basis not in FACT_BASIS:
        frappe.throw(_("Невірний метод факту"))
    if fact_basis == "cash" and not frappe.db.get_single_value("BeeOne Settings", "use_cash_basis_reporting"):
        frappe.throw(_("Касовий метод звітності вимкнено"))
    filters.fact_basis = fact_basis

    periodicity = filters.get("periodicity") or PERIODICITY[0]
    if periodicity not in PERIODICITY:
        frappe.throw(_("Невірна періодичність"))
    filters.periodicity = periodicity

    deviation_view = filters.get("deviation_view") or DEVIATION_VIEW[-1]
    if deviation_view not in DEVIATION_VIEW:
        frappe.throw(_("Невірний вигляд відхилення"))
    filters.deviation_view = deviation_view

    threshold = filters.get("threshold_percent")
    if threshold not in (None, ""):
        if not 0 <= float(threshold) <= 1000:
            frappe.throw(_("Поріг відхилення має бути від 0 до 1000"))


REPORT = "Budget vs Actual P&L"
KIND_LABELS = {"income": "Доходи", "expense": "Витрати"}
MEASURES = ("plan", "actual", "deviation", "plan_cumulative", "actual_cumulative")


def get_report_structure(filters=None):
    """The tab «Структура»: the items, as the rows are by default; the income / expense may be put above them. The
    resources are the plan over the actual and the cumulative plan over the cumulative actual."""
    from beeone_app.ledger.report import structure

    return structure.declare(
        [("item_kind", "Income / Expense"), ("item", "Income and Expense Item")],
        ["item"],
        [
            ("amount", "Amount", (("plan", "Plan"), ("actual", "Actual"))),
            ("cumulative", "Cumulative", (("plan_cumulative", "Cumulative Plan"), ("actual_cumulative", "Cumulative Actual"))),
        ],
    )


def _finish(row):
    """The derived figures of a group row."""
    row.setdefault("plan", 0.0)
    row.setdefault("actual", 0.0)
    row.setdefault("deviation", 0.0)
    plan = row.get("plan")
    row["fulfillment"] = round(row["actual"] / plan * 100.0, 1) if plan else 0.0
    row["deviation_percent"] = round(row["deviation"] / plan * 100.0, 1) if plan else None


def _structured(columns, rows, filters):
    """The groups of the levels the user chose with their totals (the items stay under them when the item level is
    chosen); the resources «one under another»."""
    from beeone_app.finance.report import levels
    from beeone_app.ledger.report import structure

    declared = get_report_structure(filters)
    settings = structure.settings_of(REPORT)
    dimensions = {
        "item_kind": (
            lambda r: r.get("item_kind"),
            lambda r: frappe._(KIND_LABELS.get(r.get("item_kind")) or levels.NOT_SET),
        ),
    }
    grouped_columns, grouped = levels.regroup(
        columns, rows, declared, settings, dimensions, dict.fromkeys(MEASURES, "sum"), detail="item", finish=_finish
    )
    if grouped is rows:
        for row in rows:
            row.pop("item_kind", None)  # the rows by default stay as they were
    columns, rows = grouped_columns, grouped
    return structure.stack(columns, rows, declared, settings)


def execute(filters=None):
    """Return columns and rows calculated from Budget Register and Income Expense."""
    _check_access()
    filters = frappe._dict(filters or {})
    validate_filters(filters)

    conditions = ["budget_kind = 'income_expense'", "scenario = %(scenario)s", "plan_period >= %(period_from)s", "plan_period <= %(period_to)s"]
    values = {"scenario": filters.scenario, "period_from": filters.period_from, "period_to": filters.period_to}
    if filters.get("organization"):
        conditions.append("organization = %(organization)s")
        values["organization"] = filters.organization
    if filters.get("department"):
        conditions.append("department = %(department)s")
        values["department"] = filters.department
    if filters.get("business_line"):
        conditions.append("business_line = %(business_line)s")
        values["business_line"] = filters.business_line
    if filters.get("income_expense_item"):
        conditions.append("item = %(income_expense_item)s")
        values["income_expense_item"] = filters.income_expense_item

    plan_rows = frappe.db.sql(f"""
        SELECT item, direction, SUM(amount) as plan
        FROM `tabBudget Register`
        WHERE {" AND ".join(conditions)}
        GROUP BY item, direction
    """, values, as_dict=True)

    actual_table = "tabIncome Expense" if filters.get("fact_basis") != "cash" else "tabIncome Expense Cash Basis"
    act_conditions = ["posting_date >= %(period_from)s", "posting_date <= %(period_to)s"]
    act_values = {"period_from": filters.period_from, "period_to": filters.period_to}
    if filters.get("organization"):
        act_conditions.append("organization = %(organization)s")
        act_values["organization"] = filters.organization
    if filters.get("department"):
        act_conditions.append("department = %(department)s")
        act_values["department"] = filters.department
    if filters.get("business_line"):
        act_conditions.append("business_line = %(business_line)s")
        act_values["business_line"] = filters.business_line
    if filters.get("income_expense_item"):
        act_conditions.append("income_expense_item = %(income_expense_item)s")
        act_values["income_expense_item"] = filters.income_expense_item

    actual_rows = frappe.db.sql(f"""
        SELECT income_expense_item as item, SUM(income) as actual_income, SUM(expense) as actual_expense
        FROM `{actual_table}`
        WHERE {" AND ".join(act_conditions)}
        GROUP BY income_expense_item
    """, act_values, as_dict=True)

    plan_map = {r.item: r for r in plan_rows}
    act_map = {r.item: r for r in actual_rows}
    all_items = sorted(set(plan_map.keys()) | set(act_map.keys()))

    items_meta = {}
    if all_items:
        items_meta = {
            d.name: d for d in frappe.get_all(
                "Income Expense Item",
                filters={"name": ["in", all_items]},
                fields=["name", "item_kind", "title"]
            )
        }

    rows = []
    for item_name in all_items:
        p_row = plan_map.get(item_name)
        a_row = act_map.get(item_name)
        meta = items_meta.get(item_name)
        item_kind = meta.item_kind if meta else (p_row.direction if p_row else "income")

        plan_val = float(p_row.plan or 0.0) if p_row else 0.0
        if item_kind == "income":
            act_val = float(a_row.actual_income or 0.0) if a_row else 0.0
            deviation = act_val - plan_val
        else:
            act_val = float(a_row.actual_expense or 0.0) if a_row else 0.0
            deviation = plan_val - act_val

        dev_percent = round((deviation / plan_val * 100.0), 1) if plan_val else None
        fulfillment = round((act_val / plan_val * 100.0), 1) if plan_val else 0.0

        if filters.get("threshold_percent"):
            threshold = float(filters.threshold_percent)
            if dev_percent is None or abs(dev_percent) < threshold:
                continue

        rows.append({
            "item": item_name,
            "income_expense_item": item_name,
            "item_name": meta.title if meta else item_name,
            "item_kind": item_kind,
            "plan": plan_val,
            "actual": act_val,
            "deviation": deviation,
            "deviation_percent": dev_percent,
            "fulfillment": fulfillment,
            "plan_cumulative": plan_val,
            "actual_cumulative": act_val,
        })

    return _structured(get_columns(filters), rows, filters)
