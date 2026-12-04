# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Statistical reports 1-підприємництво (коротка) and 1-ПВ (квартальна): period and filling (ZVT-033, A1).

Single source of truth: docs/звітність/статистична-звітність.md. A statistical report is a Regulated Report of the kind
`stat_enterprise_short` / `stat_labour`; the generators of the kinds are `enterprise_short` and `labour`. They return
the rows of the table «Показники» with the computed value; keeping the manual values on refill is `merge_rows`.
"""

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import add_months, get_last_day, getdate

from beeone_app.tax_reporting.data import report_form_rows as forms

ZERO = Decimal(0)


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


# ---------------------------------------------------------------- period

def expected_period(kind_code, year, period_number=None):
    """(date_from, date_to) of the calendar year / quarter the form is filed for."""
    year = int(year)
    if forms.FORM_PERIODICITY[kind_code] == "year":
        return getdate(f"{year}-01-01"), getdate(f"{year}-12-31")
    quarter = int(period_number or 0)
    if not 1 <= quarter <= 4:
        return None
    start = getdate(f"{year}-{3 * quarter - 2:02d}-01")
    return start, get_last_day(add_months(start, 2))


def check_period(doc, kind_code):
    """Throw unless the period is a calendar year (1-підприємництво) / quarter (1-ПВ)."""
    form = forms.FORM_NAMES[kind_code]
    if forms.FORM_PERIODICITY[kind_code] == "year":
        ok = doc.get("periodicity") == "year" and expected_period(kind_code, doc.year) == (
            getdate(doc.period_from), getdate(doc.period_to)
        )
        if not ok:
            frappe.throw(_("Період форми {0} має бути календарним роком").format(form))
    else:
        ok = doc.get("periodicity") == "quarter" and expected_period(kind_code, doc.year, doc.period_number) == (
            getdate(doc.period_from), getdate(doc.period_to)
        )
        if not ok:
            frappe.throw(_("Період форми {0} має бути кварталом").format(form))


def check_not_fop(organization):
    if frappe.db.get_value("Organization", organization, "legal_entity_kind") == "individual_entrepreneur":
        frappe.throw(_("Для ФОП статистичні звіти не формуються"))


# ---------------------------------------------------------------- values

def to_unit(amount, unit):
    """Amount in hryvnias -> the value of the form."""
    amount = _dec(amount)
    if unit == "thousand":
        return (amount / 1000).quantize(Decimal(1), ROUND_HALF_UP)
    if unit == "thousand_1":
        return (amount / 1000).quantize(Decimal("0.1"), ROUND_HALF_UP)
    return amount.quantize(Decimal("0.01"), ROUND_HALF_UP)


def _f2_lines(organization, date_from, date_to):
    from beeone_app.ledger.data.f2_lines_section1 import F2_SECTION1_LINES
    from beeone_app.ledger.report.income_statement_f2.formulas import evaluate

    return evaluate(F2_SECTION1_LINES, organization, date_from, date_to)


def f2_amount(organization, date_from, date_to, line):
    """Exact amount of a line of section I of F2 (the same turnovers as the form: 701–703 − 704, 901–903)."""
    return _dec(_f2_lines(organization, date_from, date_to)[line])


def wage_expense(organization, date_from, date_to):
    """Debit turnover of 661 correspondent with expense accounts (ZP-1)."""
    from beeone_app.ledger.queries import corr_turnover

    return sum(
        (
            _dec(row["debit"])
            for row in corr_turnover(organization, "661", date_from, date_to)
            if str(row["corr_account"]).startswith(forms.EXPENSE_CORR_PREFIXES)
        ),
        ZERO,
    )


def average_headcount(organization, date_from, date_to):
    """Average number of staff employees by Instruction 286: Σ staff on each calendar day / calendar days.

    The state of a day is the latest Employee History record up to it (a day off keeps the state of the previous
    working day). Staff are those working with an employment type other than a civil-law contract.
    """
    date_from, date_to = getdate(date_from), getdate(date_to)
    days = (date_to - date_from).days + 1
    records = frappe.db.sql(
        """select h.employee, h.period, h.is_working, h.employment_type
        from `tabEmployee History` h join `tabEmployee` e on e.name = h.employee
        where e.organization = %(organization)s and h.period <= %(date_to)s
        order by h.employee, h.period, h.creation""",
        {"organization": organization, "date_to": date_to},
        as_dict=True,
    )
    by_employee: dict[str, list] = {}
    for record in records:
        by_employee.setdefault(record.employee, []).append(record)
    person_days = 0
    for history in by_employee.values():
        for index, record in enumerate(history):
            if not record.is_working or record.employment_type in forms.NON_STAFF_EMPLOYMENT:
                continue
            start = max(getdate(record.period), date_from)
            nxt = getdate(history[index + 1].period) - timedelta(days=1) if index + 1 < len(history) else date_to
            end = min(nxt, date_to)
            if end >= start:
                person_days += (end - start).days + 1
    return (Decimal(person_days) / days).quantize(Decimal(1), ROUND_HALF_UP)


def payroll_fund(organization, date_from, date_to):
    """Accruals of the kinds in the payroll fund (Instruction 5): accrual kinds that enter the contribution base."""
    first, last = getdate(date_from), getdate(date_to)
    rows = frappe.db.sql(
        """select sum(r.amount) from `tabPayroll Register` r
        join `tabEarning Deduction Kind` k on k.name = r.earning_kind
        join `tabEmployee` e on e.name = r.employee
        where r.organization = %(organization)s and r.record_kind = 'accrued'
          and k.earning_class = 'accrual' and k.in_ssc_base = 1
          and ifnull(e.employment_type, '') not in %(non_staff)s
          and r.pay_period >= %(first)s and r.pay_period <= %(last)s""",
        {"organization": organization, "non_staff": forms.NON_STAFF_EMPLOYMENT, "first": first, "last": last},
    )
    return _dec(rows[0][0] if rows else 0)


def hours_worked(organization, date_from, date_to):
    """Man-hours of the posted timesheets of the months of the period (worked days)."""
    rows = frappe.db.sql(
        """select sum(d.hours) from `tabTimesheet` t join `tabTimesheet Day` d on d.parent = t.name
        where t.docstatus = 1 and t.organization = %(organization)s and d.mark = 'worked'
          and t.period_month >= %(first)s and t.period_month <= %(last)s""",
        {"organization": organization, "first": getdate(date_from), "last": getdate(date_to)},
    )
    return _dec(rows[0][0] if rows else 0)


# ---------------------------------------------------------------- generators

def _row(kind_code, code, value, formula=None):
    _code, title, source, unit = next(r for r in forms.rows_of(kind_code) if r[0] == code)
    return {
        "section": forms.SECTION,
        "row_code": code,
        "row_title": title,
        "value": value,
        "is_manual": 0,
        "source": source,
        "formula": formula or "",
    }


def enterprise_short(report):
    """Rows of 1-підприємництво (коротка) for the year of the report."""
    org, start, end = report.organization, getdate(report.period_from), getdate(report.period_to)
    f2 = _f2_lines(org, start, end)
    values = {
        "revenue": to_unit(f2[forms.REVENUE_F2_LINE], "thousand"),
        "cost_of_sales": to_unit(f2[forms.COST_OF_SALES_F2_LINE], "thousand"),
        "employees_avg": average_headcount(org, start, end),
        "payroll_fund": to_unit(wage_expense(org, start, end), "thousand"),
    }
    formulas = {"revenue": f"F2.{forms.REVENUE_F2_LINE}", "cost_of_sales": f"F2.{forms.COST_OF_SALES_F2_LINE}"}
    kind = "stat_enterprise_short"
    return [_row(kind, code, values[code], formulas.get(code)) for code, *_rest in forms.rows_of(kind)]


def labour(report):
    """Rows of 1-ПВ (квартальна) for the quarter of the report."""
    org, start, end = report.organization, getdate(report.period_from), getdate(report.period_to)
    values = {
        "employees_avg": average_headcount(org, start, end),
        "payroll_fund": to_unit(payroll_fund(org, start, end), "thousand_1"),
        "hours_worked": to_unit(hours_worked(org, start, end), "hours"),
    }
    return [_row("stat_labour", code, values[code]) for code, *_rest in forms.rows_of("stat_labour")]


def _new_statistics(kind):
    def generator(report):
        from beeone_app.tax_reporting.forms import statistics_2026
        filters = {"organization": report.organization, "date_from": report.period_from, "date_to": report.period_to}
        values = statistics_2026.execute(kind, filters)[1]
        return [_row(kind, row["line_code"], row["value"]) for row in values]
    return generator


GENERATORS = {"stat_enterprise_short": enterprise_short, "stat_labour": labour,
              **{kind: _new_statistics(kind) for kind in ("stat_wage_debt", "stat_investments", "stat_wholesale",
                                                           "stat_retail_stock", "stat_services_trade", "stat_ict")}}


def merge_rows(existing, computed):
    """Rows for the table: computed rows in the order of the form; a manual value of an existing row is kept."""
    manual = {r.get("row_code"): r for r in existing if r.get("is_manual")}
    result = []
    for row in computed:
        old = manual.get(row["row_code"])
        if old is not None:
            row = {**row, "value": old.get("value"), "is_manual": 1}
        result.append(row)
    result.extend(row for row in existing if row.get("is_manual") and row.get("row_code") not in {r["row_code"] for r in result})
    return result


def fill(report):
    """The «Заповнити» of a statistical report: check organization and period, calculate, keep manual values."""
    kind_code = report.report_kind
    check_not_fop(report.organization)
    check_period(report, kind_code)
    computed = GENERATORS[kind_code](report)
    rows = merge_rows([r.as_dict() for r in report.get("rows") or []], computed)
    report.set("rows", [])
    for row in rows:
        report.append("rows", row)
    report.amount_to_pay = 0
    report.amount_refund = 0
    return report
