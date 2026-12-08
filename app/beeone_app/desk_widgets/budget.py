"""Widget «Бюджет план/факт» of the manager desktop.

Plan: the register «Бюджети» (Budget Register) of the main planning scenario (the default active one), the budget
of income and expenses; fact: the register «Доходи і витрати» (Income Expense, by accrual) — the same sums as the report
«План-факт доходів і витрат» (budget_vs_actual_pnl). The tax burden: the budget of cash flows of the item «Податки»
(and its sub-items) against the payments of the register «Грошові кошти» (Cash Balance), as the report «План-факт руху
грошей». Without a plan of the period the widget is empty: no figure is made up.
"""

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.desk_widgets import common

PLAN = "Budget Register"
FACT = "Income Expense"
CASH = "Cash Balance"
REPORT = "Budget vs Actual P&L"
DEVIATION_ROWS = 6
TAXES_ITEM = "taxes"  # predefined id of the cash flow item «Податки»


def scenario() -> str | None:
    """The main planning scenario: the default active one, else the first active one."""
    for filters in ({"is_default": 1, "is_active": 1, "deletion_mark": 0}, {"is_active": 1, "deletion_mark": 0}):
        names = frappe.get_all("Planning Scenario", filters=filters, pluck="name", order_by="name asc", limit=1)
        if names:
            return names[0]
    return None


def _dims(doctype: str, options: dict) -> list:
    return [[doctype, f, "=", options[f]] for f in ("business_line", "organization") if options.get(f)]


def _plan(options, kind, start, end, name, group_by=("item", "business_line")) -> list:
    return frappe.get_list(
        PLAN,
        filters=[[PLAN, "budget_kind", "=", kind], [PLAN, "scenario", "=", name],
                 [PLAN, "plan_period", "between", [str(start), str(end)]], *_dims(PLAN, options)],
        fields=[*group_by, {"SUM": "amount", "as": "plan"}], group_by=", ".join(group_by), limit_page_length=0,
        order_by=None,
    )


def _kinds(items) -> dict:
    rows = frappe.get_all("Income Expense Item", filters={"name": ["in", list(items) or [""]]}, fields=["name", "item_kind", "title"])
    return {r.name: r for r in rows}


def _card(plan, fact, expense=False) -> dict:
    """Plan, fact and fulfilment; the tone: income — ≥ 100 % good, ≥ 90 % warning; expense — ≤ 100 % good."""
    done = common.percent(fact, plan)
    if done is None:
        tone = ""
    elif expense:
        tone = "good" if done <= 100 else "bad"
    else:
        tone = "good" if done >= 100 else "warn" if done >= 90 else "bad"
    return {"plan": flt(plan, 2), "fact": flt(fact, 2), "percent": done, "tone": tone}


def budget(options: dict) -> dict:
    """Income, expenses and the result (plan, fact, %), plan and fact of the income by business line, the deviations
    of the expense items, the tax burden."""
    frappe.has_permission(PLAN, "read", throw=True)
    period = options.get("period") or "month"
    start, end = common.period_range(period, None)
    if period == "month":
        end = frappe.utils.get_last_day(start)  # a plan is for the whole month
    name = scenario()
    out = {"period": period, "from": str(start), "to": str(end), "scenario": name, "currency": common.currency()}
    out["open"] = common.report_link(REPORT, {"period_from": start, "period_to": end, "scenario": name,
                                              "business_line": options.get("business_line"),
                                              "organization": options.get("organization")})
    if not name:
        out["empty"] = 1
        return out
    plan_rows = _plan(options, "income_expense", start, end, name)
    fact_rows = frappe.get_list(
        FACT,
        filters=[[FACT, "posting_date", "between", [str(start), str(end)]], *_dims(FACT, options)],
        fields=["income_expense_item", "business_line", {"SUM": "income", "as": "income"}, {"SUM": "expense", "as": "expense"}],
        group_by="income_expense_item, business_line", limit_page_length=0, order_by=None,
    )
    meta = _kinds({r.item for r in plan_rows} | {r.income_expense_item for r in fact_rows})

    def kind(item):
        return meta[item].item_kind if item in meta else "income"

    items, lines = {}, {}  # item -> [plan, fact]; business line -> [plan, fact] of the income
    for r in plan_rows:
        items.setdefault(r.item, [0.0, 0.0])[0] += flt(r.plan)
        if kind(r.item) == "income":
            lines.setdefault(r.business_line or "", [0.0, 0.0])[0] += flt(r.plan)
    for r in fact_rows:
        fact = flt(r.income) if kind(r.income_expense_item) == "income" else flt(r.expense)
        items.setdefault(r.income_expense_item, [0.0, 0.0])[1] += fact
        if kind(r.income_expense_item) == "income":
            lines.setdefault(r.business_line or "", [0.0, 0.0])[1] += fact
    income = [sum(v[i] for k, v in items.items() if kind(k) == "income") for i in (0, 1)]
    expense = [sum(v[i] for k, v in items.items() if kind(k) == "expense") for i in (0, 1)]
    if not income[0] and not expense[0]:
        out["empty"] = 1  # no plan of the period
        return out
    out["income"] = _card(*income)
    out["expense"] = _card(*expense, expense=True)
    out["result"] = _card(income[0] - expense[0], income[1] - expense[1])
    names = common.titles("Business Line", lines)
    out["lines"] = sorted(
        ({"key": k, "label": names.get(k) or _(common.NOT_SET), "plan": flt(v[0], 2), "fact": flt(v[1], 2)} for k, v in lines.items()),
        key=lambda r: -max(r["plan"], r["fact"]),
    )[: common.MAX_PARTS]
    deviations = [
        {"item": k, "label": meta[k].title if k in meta else k or _(common.NOT_SET), "plan": flt(v[0], 2), "fact": flt(v[1], 2),
         "deviation": flt(v[1] - v[0], 2)}
        for k, v in items.items()
        if kind(k) == "expense" and (v[0] or v[1])
    ]
    out["deviations"] = sorted(deviations, key=lambda r: -abs(r["deviation"]))[:DEVIATION_ROWS]
    out["taxes"] = taxes(options, start, end, name)
    return out


def tax_items() -> dict:
    """{cash flow item: the row it is shown in}: the item «Податки» and its sub-items (a sub-item of a sub-item is
    shown in the row of the sub-item)."""
    root = frappe.db.get_value("Cash Flow Item", {"predefined_id": TAXES_ITEM}, "name")
    if not root:
        return {}
    rows, queue = {root: root}, [root]
    while queue:
        children = frappe.get_all("Cash Flow Item", filters={"parent_item": ["in", queue]}, fields=["name", "parent_item"])
        queue = [c.name for c in children if c.name not in rows]
        for c in children:
            if c.name not in rows:
                rows[c.name] = c.name if rows[c.parent_item] == root else rows[c.parent_item]
    return rows


def taxes(options: dict, start, end, name) -> dict | None:
    """Plan and fact of the taxes of the period: the plan of the cash flow budget, the fact of the payments."""
    if not frappe.has_permission(CASH, "read"):
        return None
    shown = tax_items()
    if not shown:
        return None
    plan = {}
    # the register of the money has no business line: the taxes are of the organization (or of all of them)
    for r in _plan({**options, "business_line": ""}, "cash_flow", start, end, name, group_by=("item",)):
        if r.item in shown:
            plan[shown[r.item]] = plan.get(shown[r.item], 0.0) + flt(r.plan)
    fact = {}
    cash_filters = [[CASH, "posting_date", "between", [str(start), str(end)]], [CASH, "direction", "=", "expense"],
                    [CASH, "cash_flow_item", "in", list(shown)]]
    if options.get("organization"):
        cash_filters.append([CASH, "organization", "=", options["organization"]])
    for r in frappe.get_list(CASH, filters=cash_filters, fields=["cash_flow_item", {"SUM": "amount", "as": "amount"}],
                             group_by="cash_flow_item", limit_page_length=0, order_by=None):
        # the register writes a payment with the minus sign
        fact[shown[r.cash_flow_item]] = fact.get(shown[r.cash_flow_item], 0.0) + abs(flt(r.amount))
    keys = [k for k in shown.values() if plan.get(k) or fact.get(k)]
    if not keys:
        return None
    names = common.titles("Cash Flow Item", keys)
    rows = [{"label": names.get(k, k), "plan": flt(plan.get(k), 2), "fact": flt(fact.get(k), 2)} for k in dict.fromkeys(keys)]
    total_plan, total_fact = sum(r["plan"] for r in rows), sum(r["fact"] for r in rows)
    return {"plan": flt(total_plan, 2), "fact": flt(total_fact, 2), "deviation": flt(total_fact - total_plan, 2),
            "rows": sorted(rows, key=lambda r: -max(r["plan"], r["fact"]))}
