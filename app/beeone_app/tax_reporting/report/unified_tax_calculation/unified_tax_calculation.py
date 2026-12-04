"""ZVT-015 Unified Tax Calculation report structure.

Filling of Appendix 4ДФ (PIT / military levy) and Appendix 1 (Д1) (SSC), checks
PT-1..PT-7 and the XML export belong to the behavior tasks; this module defines
the shared filter and column contract of docs/звітність/звіт-пдфо-вз-есв.md
only. The period is the period of the report (a month or a quarter); `report_kind` switches the indicator set.
The dates (columns 7, 8) and dividends (income code 109) of Appendix 4ДФ are in `appendix_4df.py`.
"""

from copy import deepcopy

import frappe
from frappe.utils import flt, getdate

from beeone_app.ledger.report import structure

REPORT = "Unified Tax Calculation"
REPORT_KINDS = "tax_calc_pit\nssc_report"
REPORT_TYPES = "original\nnew_original\ncorrecting"

FILTERS = [
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization", "reqd": 1},
    {"fieldname": "report_kind", "label": "Report Kind", "fieldtype": "Select",
     "options": REPORT_KINDS, "default": "tax_calc_pit", "reqd": 1},
    {"fieldname": "year", "label": "Year", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "period_number", "label": "Period Number", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "report_type", "label": "Report Type", "fieldtype": "Select",
     "options": REPORT_TYPES, "default": "original", "reqd": 1},
    {"fieldname": "include_dismissed", "label": "Include Dismissed", "fieldtype": "Check",
     "default": 1},
]

COLUMNS = [
    {"fieldname": "row_no", "label": "No", "fieldtype": "Int", "width": 50},
    {"fieldname": "tin", "label": "TIN", "fieldtype": "Data", "width": 110},
    {"fieldname": "full_name", "label": "Full Name", "fieldtype": "Data", "width": 220},
    {"fieldname": "hire_date", "label": "Hire Date", "fieldtype": "Date", "width": 100},
    {"fieldname": "dismissal_date", "label": "Dismissal Date", "fieldtype": "Date", "width": 100},
    {"fieldname": "income_code", "label": "Income Code", "fieldtype": "Data", "width": 90},
    {"fieldname": "ssc_category", "label": "SSC Category", "fieldtype": "Data", "width": 90},
    {"fieldname": "earning_type", "label": "Earning Type", "fieldtype": "Data", "width": 150},
    {"fieldname": "accrued", "label": "Accrued", "fieldtype": "Currency", "width": 120},
    {"fieldname": "paid", "label": "Paid", "fieldtype": "Currency", "width": 120},
    {"fieldname": "pit_accrued", "label": "PIT Accrued", "fieldtype": "Currency", "width": 120},
    {"fieldname": "pit_withheld", "label": "PIT Withheld", "fieldtype": "Currency", "width": 120},
    {"fieldname": "military_levy_accrued", "label": "Military Levy Accrued",
     "fieldtype": "Currency", "width": 120},
    {"fieldname": "military_levy_withheld", "label": "Military Levy Withheld",
     "fieldtype": "Currency", "width": 120},
    {"fieldname": "social_benefit_code", "label": "Social Benefit Code",
     "fieldtype": "Data", "width": 90},
    {"fieldname": "social_benefit", "label": "Social Benefit", "fieldtype": "Currency",
     "width": 120},
    {"fieldname": "person_flag", "label": "Person Flag", "fieldtype": "Data", "width": 110},
    {"fieldname": "ssc_base", "label": "SSC Base", "fieldtype": "Currency", "width": 120},
    {"fieldname": "ssc_accrued", "label": "SSC Accrued", "fieldtype": "Currency", "width": 120},
    {"fieldname": "ssc_withheld", "label": "SSC Withheld", "fieldtype": "Currency", "width": 120},
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


SALARY_INCOME_CODE = "101"


def _payroll_lines(organization, start, end):
    """Rows of the posted Payroll Accrual documents of the quarter: (table, employee, month, calc_method, base, amount)."""
    result = []
    for table, doctype in (
        ("accruals", "Payroll Accrual Item"),
        ("deductions", "Payroll Accrual Deduction"),
        ("contributions", "Payroll Accrual Contribution"),
    ):
        base = "0" if table == "accruals" else "t.base_amount"
        rate = "0" if table == "accruals" else "t.rate_percent"
        for row in frappe.db.sql(
            f"""select t.employee, a.pay_period, k.code as kind_code, k.income_code, k.is_taxable, k.in_ssc_base, k.calc_method, {base} as base_amount, {rate} as rate_percent, t.amount
                from `tab{doctype}` t
                join `tabPayroll Accrual` a on a.name = t.parent
                left join `tabEarning Deduction Kind` k on k.name = t.earning_kind
                where a.docstatus = 1 and a.organization = %(organization)s and a.pay_period between %(start)s and %(end)s
                order by a.pay_period, a.name, t.idx""",
            {"organization": organization, "start": start, "end": end},
            as_dict=True,
        ):
            result.append((table, row))
    return result


PIT_RATE, MILITARY_LEVY_RATE = 0.18, 0.05  # a payout of a former quarter without its accrual in this one


def paid_net(organization, start, end):
    """{employee: the net wage paid in the quarter} — the payroll statements paid on the dates of the quarter (whatever
    month they pay for)."""
    return {r[0]: flt(r[1]) for r in frappe.db.sql(
        """select e.employee, sum(coalesce(nullif(e.paid, 0), e.amount)) from `tabPayroll Statement Employee` e
           join `tabPayroll Statement` s on s.name = e.parent
           where s.organization = %s and s.posting_date between %s and %s and s.docstatus < 2
             and coalesce(s.state, '') in ('paid', 'partially_paid') group by e.employee""",
        (organization, start, end))}


def _paid(amounts, net):
    """(the gross income paid, PIT and military levy transferred with it) of the net paid: 4ДФ columns 3, 4, 5
    (the tax is withheld and transferred at the payout, the gross is the net brought back by the rates of the person)."""
    accrued, pit, levy = amounts["accrued"], amounts["pit"], amounts["military_levy"]
    if not net:
        return 0.0, 0.0, 0.0
    if accrued and accrued - pit - levy > 0:
        gross = net * accrued / (accrued - pit - levy)
        return round(gross, 2), round(gross * pit / accrued, 2), round(gross * levy / accrued, 2)
    gross = net / (1 - PIT_RATE - MILITARY_LEVY_RATE)
    return round(gross, 2), round(gross * PIT_RATE, 2), round(gross * MILITARY_LEVY_RATE, 2)


def salary_rows(organization, start, end, report_kind):
    """Rows by individual and income code/category of the accruals of the period: accrued, PIT and military levy of Appendix 4ДФ, or
    the SSC base and amount of Appendix 1 (Д1) per month (docs/звітність/звіт-пдфо-вз-есв.md). Sorted by the full name."""
    from beeone_app.tax_reporting.report.unified_tax_calculation import appendix_4df

    from beeone_app.payroll.insurance import disabled_on, employment_on
    from frappe.utils import get_last_day

    start, end = getdate(start), getdate(end)
    groups = {}
    for table, line in _payroll_lines(organization, start, end):
        month = str(line.pay_period)[:7]
        key = (line.employee, month)
        entry = groups.setdefault(key, {"accruals": [], "pit": 0.0, "military_levy": 0.0,
                                        "ssc_base": 0.0, "ssc": 0.0, "preferential": False})
        if table == "accruals":
            entry["accruals"].append(line)
        elif table == "deductions" and line.calc_method in ("pit", "military_levy"):
            entry[line.calc_method] += flt(line.amount)
        elif table == "contributions" and line.calc_method == "ssc":
            entry["ssc_base"] += flt(line.base_amount)
            entry["ssc"] += flt(line.amount)
            entry["preferential"] |= flt(line.rate_percent) == 8.41
    paid = paid_net(organization, start, end) if report_kind != "ssc_report" else {}
    people = {employee for employee, _month in groups} | set(paid)
    rows = []
    for employee in sorted(people):
        individual = frappe.db.get_value("Employee", employee, "individual")
        person = frappe.db.get_value("Individual", individual, ["tax_id", "full_name"], as_dict=True) if individual else None
        identity = {"tin": (person or {}).get("tax_id"), "full_name": (person or {}).get("full_name") or employee,
                    **appendix_4df.employment_dates(individual, organization, start, end)}
        employee_rows = {}
        for (emp, month), amounts in groups.items():
            if emp != employee:
                continue
            day = get_last_day(month + "-01")
            employment = employment_on(employee, day)
            disabled = (disabled_on(employee, day) or amounts["preferential"]) and employment != "civil_contract"
            if report_kind == "ssc_report":
                if not (amounts["ssc_base"] or amounts["ssc"]):
                    continue
                categories = {}
                for line in amounts["accruals"]:
                    if not line.in_ssc_base:
                        continue
                    category = ssc_category(employment, disabled, line.kind_code)
                    categories[category] = categories.get(category, 0.0) + flt(line.amount)
                if not categories:
                    categories[ssc_category(employment, disabled)] = amounts["ssc_base"]
                bases = _allocate(amounts["ssc_base"], categories)
                contributions = _allocate(amounts["ssc"], categories)
                for category, accrued in categories.items():
                    rows.append({**identity, "ssc_category": category, "earning_type": month,
                                 "employment_type": employment, "accrued": round(accrued, 2),
                                 "ssc_base": bases[category], "ssc_accrued": contributions[category], "ssc_withheld": 0})
                continue
            codes, taxable = {}, {}
            for line in amounts["accruals"]:
                code = income_code(line, employment)
                codes[code] = codes.get(code, 0.0) + flt(line.amount)
                taxable[code] = taxable.get(code, 0.0) + (flt(line.amount) if line.is_taxable else 0)
            if not codes:
                codes[income_code({}, employment)] = 0.0
                taxable = dict(codes)
            pit = _allocate(amounts["pit"], taxable)
            levy = _allocate(amounts["military_levy"], taxable)
            for code, accrued in codes.items():
                row = employee_rows.setdefault(code, {**identity, "income_code": code, "accrued": 0.0,
                                                      "pit_accrued": 0.0, "military_levy_accrued": 0.0})
                row["accrued"] += round(accrued, 2)
                row["pit_accrued"] += pit[code]
                row["military_levy_accrued"] += levy[code]
        if report_kind == "ssc_report":
            continue
        if not employee_rows and paid.get(employee):
            code = income_code({}, employment_on(employee, end))
            employee_rows[code] = {**identity, "income_code": code, "accrued": 0.0,
                                   "pit_accrued": 0.0, "military_levy_accrued": 0.0}
        weights = {code: row["accrued"] - row["pit_accrued"] - row["military_levy_accrued"]
                   for code, row in employee_rows.items()}
        paid_parts = _allocate(paid.get(employee, 0), weights)
        for code, row in employee_rows.items():
            gross, pit_paid, levy_paid = _paid({"accrued": row["accrued"], "pit": row["pit_accrued"],
                                              "military_levy": row["military_levy_accrued"]}, paid_parts[code])
            row.update(paid=gross, pit_withheld=pit_paid, military_levy_withheld=levy_paid)
            if any(row[k] for k in ("accrued", "paid", "pit_accrued", "military_levy_accrued")):
                rows.append(row)
    return sorted(rows, key=lambda r: (r["full_name"] or "", r.get("earning_type") or "", r.get("income_code") or "",
                                       r.get("ssc_category") or ""))


def income_code(line, employment):
    """Explicit accrual classification wins; ordinary sick/vacation pay is wage income (DPS)."""
    return (line.get("income_code") or ("128" if line.get("kind_code") == "maternity_pay" else
            "102" if employment == "civil_contract" else "101"))


def ssc_category(employment, disabled, kind_code=None):
    if employment == "civil_contract":
        return "26"
    if kind_code in ("sick_pay", "sick_pay_fund"):
        return "36" if disabled else "29"
    if kind_code == "maternity_pay":
        return "43" if disabled else "42"
    return "2" if disabled else "1"


def _allocate(total, weights):
    """Allocate a stored total, keeping the rounding remainder on the last non-zero weight."""
    out = dict.fromkeys(weights, 0.0)
    active = [k for k, v in weights.items() if v]
    denominator = sum(weights.values())
    if not active or not denominator:
        if out:
            out[next(iter(out))] = round(flt(total), 2)
        return out
    for key in active[:-1]:
        out[key] = round(flt(total) * weights[key] / denominator, 2)
    out[active[-1]] = round(flt(total) - sum(out.values()), 2)
    return out


def get_report_structure(filters=None):
    """The tab «Структура» of the appendices 4ДФ / Д1: the rows of the individuals as the blank has them (the only
    level is the line of the form); the resources are the accrued amounts over the paid / withheld ones."""
    return structure.form_structure(
        [
            ("income", "Income", (("accrued", "Accrued"), ("paid", "Paid"))),
            ("pit", "PIT", (("pit_accrued", "PIT Accrued"), ("pit_withheld", "PIT Withheld"))),
            (
                "military_levy",
                "Military Levy",
                (("military_levy_accrued", "Military Levy Accrued"), ("military_levy_withheld", "Military Levy Withheld")),
            ),
            ("ssc", "SSC", (("ssc_accrued", "SSC Accrued"), ("ssc_withheld", "SSC Withheld"))),
        ]
    )


def execute(filters=None):
    """Appendix 4ДФ (`tax_calc_pit`): the accruals of the period by individual and income code, then the dividends (109);
    Appendix 1 (Д1, `ssc_report`): the SSC base and amount per individual and month."""
    from beeone_app.tax_reporting.report.unified_tax_calculation import appendix_4df

    filters = frappe._dict(filters or {})
    data = []
    has_dates = bool(filters.get("date_from") and filters.get("date_to"))
    has_quarter = bool(filters.get("year") and filters.get("period_number"))
    if filters.organization and (has_dates or has_quarter):
        if has_dates:
            start, end = getdate(filters.date_from), getdate(filters.date_to)
        else:
            start, end = appendix_4df.quarter_bounds(filters.year, filters.period_number)
        data = salary_rows(filters.organization, start, end, filters.report_kind)
        if filters.report_kind != "ssc_report":
            data += appendix_4df.dividend_rows(filters.organization, start, end)
        for number, row in enumerate(data, 1):
            row["row_no"] = number
    return structure.stacked(REPORT, get_columns(), data, get_report_structure(filters))
