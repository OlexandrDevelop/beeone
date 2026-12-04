"""Figures of the Script Report «Payroll Summary» (ZAR-093): facts from the registers, grouping, totals, control.

Source: docs/зарплата/звіт-зведення-нарахувань.md (Колонки (показники), Перевірка правильності).
The caller (payroll_summary.py) passes the normalized filters and the register conditions.
"""

from collections import defaultdict
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import add_months, get_first_day, get_last_day, getdate

DIMENSIONS = ("department", "employee", "earning_kind", "business_line", "production_order")
HOURS_METHODS = ("salary", "hourly")
PLAN_METHODS = ("salary", "fixed")
CHECK_TOLERANCE = Decimal("0.005")

# measures summed from facts; the others are derived from them
BASE = ("accrued", "withheld", "employer_contribution", "qty_hours", "planned", "paid", "balance_close")
MONTHLY = (
    "accrued",
    "withheld",
    "net",
    "employer_contribution",
    "total_cost",
    "qty_hours",
    "paid",
    "planned",
    "plan_deviation",
)
LABELS = {
    "accrued": "Accrued",
    "withheld": "Withheld",
    "net": "Net Payable",
    "employer_contribution": "Employer Contribution",
    "total_cost": "Total Personnel Cost",
    "qty_hours": "Hours",
    "paid": "Paid",
    "balance_close": "Debt At End",
    "planned": "Planned",
    "plan_deviation": "Plan Deviation",
}
# «Документ-реєстратор» (administration/report/registrar_level): the document of the movements, in the order of the
# documents; the column shows it as in 1C and a double click opens it (`bo_document`)
REGISTRAR = "registrar"
DIMENSION_COLUMNS = {
    "department": ("Department", "Business Unit", 180),
    "employee": ("Employee", "Employee", 220),
    "earning_kind": ("Earning Or Deduction Kind", "Earning Deduction Kind", 200),
    "business_line": ("Business Line", "Business Line", 160),
    "production_order": ("Production Order", "Production Order", 160),
    REGISTRAR: ("Документ-реєстратор", None, 280),
}


def dec(value):
    return Decimal(str(value or 0))


def month_key(value):
    return str(get_first_day(getdate(value)))


def months_of(filters):
    start, end = getdate(filters["period"][0]), getdate(filters["period"][1])
    months, current = [], get_first_day(start)
    while current <= end:
        months.append(str(current))
        current = add_months(current, 1)
    return months


def new_fact(**dims):
    fact = {name: dims.get(name) for name in DIMENSIONS}
    fact["month"] = dims.get("month")
    fact[REGISTRAR] = dims.get(REGISTRAR)
    fact["_reg_date"], fact["_reg_time"] = dims.get("_reg_date"), dims.get("_reg_time")
    for name in BASE:
        fact[name] = Decimal(0)
    return fact


def register_facts(filters, conditions, values):
    """Register movements by month and every grouping dimension; amounts are summed with their sign (storno is negative).
    With «Документ-реєстратор» also by the document of the movements."""
    by_registrar = REGISTRAR in group_by_of(filters)
    registrar = (
        f"concat(pr.registrar_type, '\x1f', pr.registrar) as {REGISTRAR}, min(pr.posting_date) as _reg_date, "
        "min(pr.posting_time) as _reg_time,"
        if by_registrar else ""
    )
    rows = frappe.db.sql(
        f"""select {registrar} pr.pay_period, pr.department, pr.employee, pr.earning_kind, pr.business_line, pr.production_order,
            sum(case when pr.record_kind = 'accrued' then pr.amount else 0 end) as accrued,
            sum(case when pr.record_kind = 'withheld' then pr.amount else 0 end) as withheld,
            sum(case when pr.record_kind = 'employer_contribution' then pr.amount else 0 end) as employer_contribution,
            sum(case when pr.record_kind = 'accrued' and k.calc_method in %(hours_methods)s then pr.qty else 0 end) as qty_hours
        from `tabPayroll Register` pr
        left join `tabEarning Deduction Kind` k on k.name = pr.earning_kind
        where {" and ".join(conditions)}
        group by pr.pay_period, pr.department, pr.employee, pr.earning_kind, pr.business_line, pr.production_order
            {", pr.registrar_type, pr.registrar" if by_registrar else ""}""",
        {**values, "hours_methods": HOURS_METHODS},
        as_dict=True,
    )
    facts = []
    for row in rows:
        reg = {name: row.get(name) for name in (REGISTRAR, "_reg_date", "_reg_time")} if by_registrar else {}
        fact = new_fact(month=month_key(row.pay_period), **{name: row[name] for name in DIMENSIONS}, **reg)
        for name in ("accrued", "withheld", "employer_contribution", "qty_hours"):
            fact[name] = dec(row[name])
        facts.append(fact)
    return facts


def planned_facts(filters):
    """Planned accruals in force at the end of each month of the period; only «salary» and «fixed» kinds
    (percent, hourly and piecework kinds have no base in the plan)."""
    if not filters.get("compare_planned") or "accrual" not in filters["earning_class"] or filters.get("production_order"):
        return []
    kind_filters = {"calc_method": ["in", PLAN_METHODS], "earning_class": "accrual"}
    if filters.get("earning_kind"):
        kind_filters["name"] = ["in", filters["earning_kind"]]
    kinds = frappe.get_all("Earning Deduction Kind", filters=kind_filters, pluck="name")
    if not kinds:
        return []
    plan_filters = {"earning_kind": ["in", kinds], "period": ["<=", filters["period"][1]]}
    employee_filters = {}
    if filters.get("employee"):
        employee_filters["name"] = filters["employee"]
    if filters.get("organization"):
        employee_filters["organization"] = filters["organization"]
    if employee_filters:
        employees = frappe.get_all("Employee", filters=employee_filters, pluck="name")
        if not employees:
            return []
        plan_filters["employee"] = ["in", employees]
    records = frappe.get_all(
        "Planned Earnings",
        filters=plan_filters,
        fields=["employee", "earning_kind", "period", "is_active", "amount", "cost_department", "business_line"],
        order_by="period asc",
        limit_page_length=0,
    )
    history = defaultdict(list)
    for record in records:
        history[(record.employee, record.earning_kind)].append(record)
    from beeone_app.payroll.planned import plan_day

    facts = []
    for month in months_of(filters):
        for (employee, _kind), items in history.items():
            # the plan of a month of dismissal is the one of the dismissal date (it stops from the next day)
            month_end = plan_day(employee, getdate(month))
            current = [item for item in items if getdate(item.period) <= month_end]
            if not current or not current[-1].is_active:
                continue
            record = current[-1]
            if filters.get("department") and record.cost_department != filters["department"]:
                continue
            if filters.get("business_line") and record.business_line != filters["business_line"]:
                continue
            fact = new_fact(
                month=month,
                department=record.cost_department,
                employee=record.employee,
                earning_kind=record.earning_kind,
                business_line=record.business_line,
            )
            fact["planned"] = dec(record.amount)
            facts.append(fact)
    return facts


def settlement_facts(filters, employees):
    """Payouts (expense of Payroll Settlements) by the month of the payout and the debt at the end of the period.

    The facts carry no kind, line or order: they appear only where the grouping is down to the employee. The debt
    is one fact of the employee without a month."""
    if not employees:
        return []
    conditions = ["employee in %(employees)s"]
    values = {"employees": list(employees), "start": filters["period"][0], "end": filters["period"][1]}
    if filters.get("organization"):
        conditions.append("organization = %(organization)s")
        values["organization"] = filters["organization"]
    where = " and ".join(conditions)
    by_registrar = REGISTRAR in group_by_of(filters)
    registrar = f", concat(registrar_type, '\x1f', registrar) as {REGISTRAR}, min(posting_time) as _reg_time" if by_registrar else ""
    paid = frappe.db.sql(
        f"""select employee, posting_date, -sum(amount) as amount{registrar}
        from `tabPayroll Settlements`
        where {where} and direction = 'expense' and posting_date >= %(start)s and posting_date <= %(end)s
        group by employee, posting_date{", registrar_type, registrar" if by_registrar else ""}""",
        values,
        as_dict=True,
    )
    debts = frappe.db.sql(
        f"""select employee,
            sum(amount) as amount
        from `tabPayroll Settlements`
        where {where} and posting_date <= %(end)s group by employee""",
        values,
        as_dict=True,
    )
    facts = []
    for row in paid:
        reg = {REGISTRAR: row.get(REGISTRAR), "_reg_date": row.posting_date, "_reg_time": row.get("_reg_time")} if by_registrar else {}
        fact = new_fact(month=month_key(row.posting_date), employee=row.employee, department=employees[row.employee], **reg)
        fact["paid"] = dec(row.amount)
        facts.append(fact)
    for row in debts:
        fact = new_fact(employee=row.employee, department=employees[row.employee])
        fact["balance_close"] = dec(row.amount)
        facts.append(fact)
    return facts


def last_departments(facts):
    """Department of each employee: the one of the latest register month (settlements have no department)."""
    result = {}
    for fact in sorted((f for f in facts if f["employee"]), key=lambda f: f["month"]):
        result[fact["employee"]] = fact["department"]
    return result


def collect(filters, conditions, values):
    """Facts of the report; payouts and debt are taken only when the grouping goes down to the employee."""
    facts = register_facts(filters, conditions, values) + planned_facts(filters)
    if "employee" in group_by_of(filters):
        facts += settlement_facts(filters, last_departments(facts))
    return facts


def group_by_of(filters):
    from beeone_app.payroll.report.payroll_summary.payroll_summary import DEFAULT_GROUP_BY, DIMENSIONS as ALLOWED, parse_list

    chosen = [name for name in parse_list(filters.get("group_by")) if name in ALLOWED]
    return list(dict.fromkeys(chosen)) or list(DEFAULT_GROUP_BY)


def measures(facts):
    total = {name: sum((f[name] for f in facts), Decimal(0)) for name in BASE}
    total["net"] = total["accrued"] - total["withheld"]
    total["total_cost"] = total["accrued"] + total["employer_contribution"]
    total["plan_deviation"] = total["accrued"] - total["planned"]
    return total


def titles(dimension, names):
    """Display value for sorting: the full name of an employee, «Видаткова накладна … від …» of a document, the name of
    the others."""
    if dimension == REGISTRAR and names:
        from beeone_app.administration.report import registrar_level

        return registrar_level.titles(set(names))
    if dimension != "employee" or not names:
        return {name: name for name in names}
    rows = frappe.get_all("Employee", filters={"name": ["in", list(names)]}, fields=["name", "title"])
    found = {row.name: row.title or row.name for row in rows}
    return {name: found.get(name, name) for name in names}


def build_rows(facts, group_by, months, collapse):
    """Tree of rows: a subtotal row per group (indent = depth), the innermost groups are the leaves, a grand total last."""
    rows = []
    names_of = {}  # dimension -> {value: shown}

    def row_of(chunk, dimensions, values, indent):
        total = measures(chunk)
        row = {"indent": indent, "is_group": 1 if len(values) < len(dimensions) else 0, **total}
        for name, value in zip(dimensions, values):
            row[name] = value
        # payouts and debt belong to the employee: they are not shown on the rows split by kind, line or order; a
        # document shows its payouts, the debt at the end is not of a document
        settled = "employee" in dimensions and set(dimensions[: len(values)]) <= {"department", "employee", REGISTRAR}
        if not settled:
            row["paid"] = row["balance_close"] = None
        if REGISTRAR in dimensions[: len(values)]:
            row["balance_close"] = None
            key = values[dimensions.index(REGISTRAR)]
            row[REGISTRAR] = names_of[REGISTRAR].get(key, key)
            if len(values) == dimensions.index(REGISTRAR) + 1:
                from beeone_app.administration.report import registrar_level

                row["bo_document"] = registrar_level.document(key, row[REGISTRAR])
        if not collapse:
            for month in months:
                part = measures([f for f in chunk if f["month"] == month])
                for name in MONTHLY:
                    row[f"{name}_{month_suffix(month)}"] = None if name == "paid" and not settled else part[name]
        return row

    def walk(chunk, depth, values):
        if depth == len(group_by):
            return
        dimension = group_by[depth]
        buckets = defaultdict(list)
        for fact in chunk:
            buckets[fact[dimension]].append(fact)
        # a fact without the dimension (paid, planned of an unset line) is not a group of its own
        keys = [key for key in buckets if key is not None]
        names = names_of[dimension] = {**names_of.get(dimension, {}), **titles(dimension, keys)}
        if dimension == REGISTRAR:
            from beeone_app.administration.report import registrar_level

            order = {key: registrar_level.moment(buckets[key]) for key in keys}  # the documents in their order
            ordered = sorted(keys, key=lambda k: (order[k], k))
        else:
            ordered = sorted(keys, key=lambda k: (names[k] or "", k))
        for key in ordered:
            sub = buckets[key]
            rows.append(row_of(sub, group_by, values + [key], depth))
            walk(sub, depth + 1, values + [key])

    walk(facts, 0, [])
    total = row_of(facts, group_by, [], 0)
    total["is_total"] = 1
    total["is_group"] = 0
    rows.append(total)
    return rows


def month_suffix(month):
    return month[:7].replace("-", "_")


def columns_for(filters, group_by, months, collapse):
    columns = []
    for name in group_by:
        label, options, width = DIMENSION_COLUMNS[name]
        if name == REGISTRAR:  # the document as in 1C (text); a double click opens it (`bo_document`)
            columns.append({"fieldname": name, "label": _(label), "fieldtype": "Data", "width": width})
            continue
        columns.append({"fieldname": name, "label": label, "fieldtype": "Link", "options": options, "width": width})
    with_employee = "employee" in group_by
    shown = [m for m in MONTHLY if m not in ("planned", "plan_deviation") or filters.get("compare_planned")]
    shown = [m for m in shown if m != "paid" or with_employee]
    for name in shown:
        if not collapse:
            for month in months:
                columns.append(measure_column(f"{name}_{month_suffix(month)}", f"{_(LABELS[name])} {month[:7]}", name))
        columns.append(measure_column(name, _(LABELS[name]), name))
        if name == "paid":
            columns.append(measure_column("balance_close", _(LABELS["balance_close"]), "balance_close"))
    if with_employee and "paid" not in shown:
        columns.append(measure_column("balance_close", _(LABELS["balance_close"]), "balance_close"))
    return columns


def measure_column(fieldname, label, measure):
    if measure == "qty_hours":
        return {"fieldname": fieldname, "label": label, "fieldtype": "Float", "precision": 1, "width": 100}
    return {"fieldname": fieldname, "label": label, "fieldtype": "Currency", "precision": 2, "width": 130}


def summary(filters, conditions, values):
    """(columns, rows) with the months as columns (or one total when `collapse_months` is set)."""
    group_by = group_by_of(filters)
    months = months_of(filters)
    collapse = bool(frappe.utils.cint(filters.get("collapse_months")))
    rows = build_rows(collect(filters, conditions, values), group_by, months, collapse)
    return columns_for(filters, group_by, months, collapse), rows


def check_summary(filters, conditions, values):
    """Control ratios of the report for the period; each item is {report, control, ok}, `None` when there is nothing to compare.

    * net = receipts of Payroll Settlements made by the accrual documents of the period;
    * employer_contribution = credit of the account 651 of the Ledger (None without entries);
    * accrued = debit of the cost accounts against the credit of 661 (None without entries).
    The ledger ratios are taken for the organization of the report."""
    facts = register_facts(filters, conditions, values)
    report = measures(facts)
    start, end = filters["period"]
    organization = filters.get("organization")

    settle = ["registrar_type = 'Payroll Accrual'", "direction = 'receipt'", "pay_period >= %(start)s", "pay_period <= %(end)s"]
    params = {"start": start, "end": end}
    if organization:
        settle.append("organization = %(organization)s")
        params["organization"] = organization
    if filters.get("employee"):
        settle.append("employee = %(employee)s")
        params["employee"] = filters["employee"]
    receipts = dec(frappe.db.sql(f"select sum(amount) from `tabPayroll Settlements` where {' and '.join(settle)}", params)[0][0])

    ledger = ["posting_date >= %(start)s", "posting_date <= %(end)s"]
    if organization:
        ledger.append("organization = %(organization)s")

    def ledger_sum(credit, extra=""):
        found = frappe.db.sql(
            f"""select sum(amount), count(*) from `tabLedger Entry`
            where {' and '.join(ledger)} and account_cr like %(credit)s {extra}""",
            {**params, "credit": credit + "%"},
        )[0]
        return dec(found[0]) if found[1] else None

    return {
        "net": compare(report["net"], receipts),
        "employer_contribution": compare(report["employer_contribution"], ledger_sum("651")),
        "accrued": compare(report["accrued"], ledger_sum("661", "and account_dr not like '66%%'")),
    }


def compare(reported, control):
    if control is None:
        return None
    return {"report": reported, "control": control, "ok": abs(reported - control) < CHECK_TOLERANCE}
