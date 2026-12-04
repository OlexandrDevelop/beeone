"""BUD-011 report structure: Budget vs Actual Cash.

Source of truth: docs/бюджетування/звіт-план-факт-грошей.md. Defines the filter and
column contract and the server checks of the parameters; the calculation of the rows,
variants and drill-down belong to later tasks, so execute returns no rows.
"""

from copy import deepcopy

import frappe
from frappe import _
from frappe.utils import get_first_day, get_last_day, getdate, nowdate

REF_DOCTYPE = "Budget Register"
ROLES = ("Економіст", "Фінансовий директор", "Керівник")
ACTIVITIES = ("operating", "investing", "financing")
CASH_KINDS = ("cash", "bank")
PERIODICITY = ("scenario_step", "year", "none")

FILTERS = [
    {"fieldname": "period_from", "label": "Period From", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "period_to", "label": "Period To", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization"},
    {"fieldname": "scenario", "label": "Planning Scenario", "fieldtype": "Link", "options": "Planning Scenario", "reqd": 1},
    {"fieldname": "cash_kind", "label": "Cash Kind", "fieldtype": "Select", "options": "\n" + "\n".join(CASH_KINDS)},
    {"fieldname": "cash_account", "label": "Cash Account", "fieldtype": "Dynamic Link", "options": "cash_kind"},
    {"fieldname": "cash_flow_item", "label": "Cash Flow Item", "fieldtype": "Link", "options": "Cash Flow Item"},
    {"fieldname": "department", "label": "Department", "fieldtype": "Link", "options": "Business Unit"},
    {"fieldname": "business_line", "label": "Business Line", "fieldtype": "Link", "options": "Business Line"},
    {"fieldname": "cash_flow_activity", "label": "Cash Flow Activity", "fieldtype": "Select", "options": "\n" + "\n".join(ACTIVITIES)},
    {"fieldname": "include_transfers", "label": "Include Transfers", "fieldtype": "Check", "default": "0"},
    {"fieldname": "periodicity", "label": "Periodicity", "fieldtype": "Select", "options": "\n".join(PERIODICITY), "default": "scenario_step", "reqd": 1},
]

COLUMNS = [
    {"fieldname": "cash_flow_item", "label": "Cash Flow Item", "fieldtype": "Link", "options": "Cash Flow Item", "width": 240},
    {"fieldname": "plan", "label": "Plan", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "actual", "label": "Actual", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "deviation", "label": "Deviation", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "fulfillment", "label": "Fulfillment, %", "fieldtype": "Percent", "precision": 1, "width": 120},
    {"fieldname": "balance_open", "label": "Opening Balance", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "balance_close", "label": "Closing Balance", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "net_cumulative", "label": "Cumulative Net Flow", "fieldtype": "Currency", "precision": 2, "width": 140},
]


def get_filters():
    """Return an independent copy of the filter definitions."""
    return deepcopy(FILTERS)


def get_columns(filters=None):
    """Return an independent copy of the column definitions."""
    return deepcopy(COLUMNS)


def get_default_filters(today=None):
    """Defaults: the current quarter, transfers excluded, periodicity by the scenario step."""
    today = getdate(today or nowdate())
    first_month = 3 * ((today.month - 1) // 3) + 1
    start = today.replace(month=first_month, day=1)
    end = get_last_day(start.replace(month=first_month + 2))
    return {
        "period_from": str(get_first_day(start)),
        "period_to": str(end),
        "include_transfers": 0,
        "periodicity": "scenario_step",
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

    activity = filters.get("cash_flow_activity")
    if isinstance(activity, str):
        activity = [a for a in activity.split(",") if a]
    if activity and not set(activity) <= set(ACTIVITIES):
        frappe.throw(_("Невірний вид діяльності"))

    cash_kind = filters.get("cash_kind")
    if cash_kind and cash_kind not in CASH_KINDS:
        frappe.throw(_("Невірний тип грошових коштів"))

    periodicity = filters.get("periodicity") or PERIODICITY[0]
    if periodicity not in PERIODICITY:
        frappe.throw(_("Невірна періодичність"))
    filters.periodicity = periodicity


REPORT = "Budget vs Actual Cash"
KIND_LABELS = {"receipt": "Надходження", "payment": "Виплата", "expense": "Виплата"}
MEASURES = ("plan", "actual", "deviation", "balance_open", "balance_close", "net_cumulative")


def get_report_structure(filters=None):
    """The tab «Структура»: the items, as the rows are by default; the direction may be put above them. The
    resources are the plan over the actual, the balance at the start over the one at the end."""
    from beeone_app.ledger.report import structure

    return structure.declare(
        [("direction", "Direction"), ("item", "Cash Flow Item")],
        ["item"],
        [
            ("amount", "Amount", (("plan", "Plan"), ("actual", "Actual"))),
            ("balance", "Balance", (("balance_open", "Opening Balance"), ("balance_close", "Closing Balance"))),
        ],
    )


def _finish(row):
    """The derived figures of a group row."""
    row.setdefault("plan", 0.0)
    row.setdefault("actual", 0.0)
    row.setdefault("deviation", 0.0)
    row["fulfillment"] = round(row["actual"] / row["plan"] * 100.0, 1) if row.get("plan") else 0.0


def _structured(columns, rows, filters):
    """The groups of the levels the user chose with their totals (the items stay under them when the item level is
    chosen); the resources «one under another»."""
    from beeone_app.finance.report import levels
    from beeone_app.ledger.report import structure

    declared = get_report_structure(filters)
    settings = structure.settings_of(REPORT)
    dimensions = {
        "direction": (
            lambda r: r.get("direction"),
            lambda r: frappe._(KIND_LABELS.get(r.get("direction")) or levels.NOT_SET),
        ),
    }
    grouped_columns, grouped = levels.regroup(
        columns, rows, declared, settings, dimensions, dict.fromkeys(MEASURES, "sum"), detail="item", finish=_finish
    )
    if grouped is rows:
        for row in rows:
            row.pop("direction", None)  # the rows by default stay as they were
    columns, rows = grouped_columns, grouped
    return structure.stack(columns, rows, declared, settings)


def execute(filters=None):
    """Return columns and rows calculated from Budget Register and Cash Balance."""
    _check_access()
    filters = frappe._dict(filters or {})
    validate_filters(filters)

    conditions = ["budget_kind = 'cash_flow'", "scenario = %(scenario)s", "plan_period >= %(period_from)s", "plan_period <= %(period_to)s"]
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
    if filters.get("cash_flow_item"):
        conditions.append("item = %(cash_flow_item)s")
        values["cash_flow_item"] = filters.cash_flow_item

    plan_rows = frappe.db.sql(f"""
        SELECT item, direction, SUM(amount) as plan
        FROM `tabBudget Register`
        WHERE {" AND ".join(conditions)}
        GROUP BY item, direction
    """, values, as_dict=True)

    act_conditions = ["posting_date >= %(period_from)s", "posting_date <= %(period_to)s"]
    act_values = {"period_from": filters.period_from, "period_to": filters.period_to}
    if filters.get("organization"):
        act_conditions.append("organization = %(organization)s")
        act_values["organization"] = filters.organization
    if filters.get("cash_kind"):
        act_conditions.append("cash_kind = %(cash_kind)s")
        act_values["cash_kind"] = filters.cash_kind
    if filters.get("cash_account"):
        act_conditions.append("cash_account = %(cash_account)s")
        act_values["cash_account"] = filters.cash_account
    if filters.get("cash_flow_item"):
        act_conditions.append("cash_flow_item = %(cash_flow_item)s")
        act_values["cash_flow_item"] = filters.cash_flow_item

    actual_rows = frappe.db.sql(f"""
        SELECT cash_flow_item as item, direction, SUM(amount) as actual
        FROM `tabCash Balance`
        WHERE {" AND ".join(act_conditions)}
        GROUP BY cash_flow_item, direction
    """, act_values, as_dict=True)

    plan_map = {r.item: r for r in plan_rows}
    act_map = {r.item: r for r in actual_rows}
    # money movements without a cash flow item (None) come last, they do not break the sort of the item names
    all_items = sorted(set(plan_map.keys()) | set(act_map.keys()), key=lambda name: (name is None, name or ""))

    items_meta = {}
    if all_items:
        items_meta = {
            d.name: d for d in frappe.get_all(
                "Cash Flow Item",
                filters={"name": ["in", all_items]},
                fields=["name", "direction", "title"]
            )
        }

    rows = []
    for item_name in all_items:
        p_row = plan_map.get(item_name)
        a_row = act_map.get(item_name)
        meta = items_meta.get(item_name)
        direction = meta.direction if meta else (p_row.direction if p_row else "receipt")

        plan_val = float(p_row.plan or 0.0) if p_row else 0.0
        act_val = float(a_row.actual or 0.0) if a_row else 0.0

        if direction == "receipt":
            deviation = act_val - plan_val
        else:
            deviation = plan_val - act_val

        fulfillment = round((act_val / plan_val * 100.0), 1) if plan_val else 0.0

        rows.append({
            "cash_flow_item": item_name,
            "item": item_name,
            "cash_flow_item_name": meta.title if meta else item_name,
            "direction": direction,
            "plan": plan_val,
            "actual": act_val,
            "deviation": deviation,
            "fulfillment": fulfillment,
            "balance_open": 0.0,
            "balance_close": 0.0,
            "net_cumulative": 0.0,
        })

    return _structured(get_columns(filters), rows, filters)
