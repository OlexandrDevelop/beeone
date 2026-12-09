# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Vacation and Sick Leave (T-2559): the average pay, the amounts by months, the days of absence.

Source of truth: docs/зарплата/відпустка.md and docs/зарплата/лікарняний.md (Алгоритми А1–А7). The posted documents are
read by the timesheet (marks), the salary of the worked time (days of absence are not worked) and the Payroll Accrual
(rows of the month).
"""

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import add_months, get_first_day, get_last_day, getdate

VACATION, SICK, TRIP = "Vacation", "Sick Leave", "Business Trip"
TRIP_MONTHS = 2
TRIP_PAY = "business_trip_pay"
PERIOD_MONTHS = 12
CENT = Decimal("0.01")

PAID_VACATIONS = ("annual_main", "annual_additional", "study")
# the days of these vacations keep no pay: they are not days of the calculation period (А4)
UNPAID_VACATIONS = ("unpaid", "maternity", "childcare")
VACATION_PAY = "vacation_pay"
SICK_EMPLOYER, SICK_FUND, MATERNITY = "sick_pay", "sick_pay_fund", "maternity_pay"
BENEFITS = (SICK_EMPLOYER, SICK_FUND, MATERNITY)
EMPLOYER_DAYS = 5
NO_DATA = "Немає нарахувань у BeeOne"

MARK_VACATION, MARK_SICK, MARK_TRIP = "vacation", "sick", "business_trip"


def _dec(value):
    return Decimal(str(value or 0))


def _cents(value):
    return _dec(value).quantize(CENT, ROUND_HALF_UP)


def days_between(start, end):
    day, end = getdate(start), getdate(end)
    while day <= end:
        yield day
        day += timedelta(days=1)


# ---------------------------------------------------------------- posted absences


def _posted(doctype, employee, start, end, exclude=None):
    filters = {"docstatus": 1, "employee": employee, "date_from": ["<=", end], "date_to": [">=", start]}
    if exclude:
        filters["name"] = ["!=", exclude]
    fields = ["name", "date_from", "date_to"] + {VACATION: ["vacation_kind"], SICK: ["sick_kind"]}.get(doctype, [])
    return frappe.get_all(doctype, filters=filters, fields=fields, limit_page_length=0) if frappe.db.table_exists(doctype) else []


def absence_marks(employee, start, end):
    """{date: «vacation» | «sick» | «business_trip»} of the posted vacations, sick leaves and business trips of the
    employee within the dates."""
    start, end = getdate(start), getdate(end)
    marks = {}
    for doctype, mark in ((VACATION, MARK_VACATION), (SICK, MARK_SICK), (TRIP, MARK_TRIP)):
        for doc in _posted(doctype, employee, start, end):
            for day in days_between(max(getdate(doc.date_from), start), min(getdate(doc.date_to), end)):
                marks[day] = mark
    return marks


def unpaid_days(employee, start, end):
    """Days the pay was not kept (А4): sick leaves and vacations without pay, maternity, childcare."""
    start, end = getdate(start), getdate(end)
    days = set()
    for doc in _posted(SICK, employee, start, end):
        days.update(days_between(max(getdate(doc.date_from), start), min(getdate(doc.date_to), end)))
    for doc in _posted(VACATION, employee, start, end):
        if doc.vacation_kind in UNPAID_VACATIONS:
            days.update(days_between(max(getdate(doc.date_from), start), min(getdate(doc.date_to), end)))
    return days


def overlapping(doc):
    """Name of a posted vacation or sick leave of the employee that shares a day with the document."""
    for doctype in (VACATION, SICK, TRIP):
        found = _posted(doctype, doc.employee, doc.date_from, doc.date_to, exclude=doc.name if doc.doctype == doctype else None)
        if found:
            return found[0].name
    return None


# ---------------------------------------------------------------- employment


def employment_days(employee, start, end):
    """Days within the dates when the employee works (Employee History)."""
    from beeone_app.payroll.employee_history import history

    start, end = getdate(start), getdate(end)
    records = history(employee)
    days = set()
    for index, record in enumerate(records):
        if not record["is_working"]:
            # the day of the dismissal is the last working day (КЗпП ст. 47)
            day = getdate(record["period"])
            if index and records[index - 1]["is_working"] and start <= day <= end:
                days.add(day)
            continue
        first = max(getdate(record["period"]), start)
        last = end
        if index + 1 < len(records):
            last = min(end, getdate(records[index + 1]["period"]) - timedelta(days=1))
        days.update(days_between(first, last) if first <= last else ())
    return days


def first_not_working(employee, start, end):
    """The first day of the dates the employee does not work, or None."""
    working = employment_days(employee, start, end)
    for day in days_between(start, end):
        if day not in working:
            return day
    return None


# ---------------------------------------------------------------- А2–А5: the average pay


def period_months(date_from, months=PERIOD_MONTHS):
    """First days of the calendar months (12, a business trip 2) before the month of the start (А2), oldest first."""
    first = get_first_day(getdate(date_from))
    return [add_months(first, -shift) for shift in range(months, 0, -1)]


def schedule_days(employee, days):
    """The days with hours by the work schedule of the employee on each day (відрядження.md, А1)."""
    from beeone_app.payroll.employee_history import state_on
    from beeone_app.payroll.work_norm import day_hours

    out = []
    for day in days:
        state = state_on(employee, day)
        schedule = state and state.get("work_schedule")
        if schedule and day_hours(schedule, day) > 0:
            out.append(day)
    return out


def _month_earnings(organization, employee, month, sick):
    """Pay of the month (А3): the posted accruals; benefits excluded; a sick leave counts only the ЄСВ base kinds."""
    conditions = "and k.in_ssc_base = 1" if sick else ""
    row = frappe.db.sql(
        f"""select coalesce(sum(i.amount), 0), count(*)
        from `tabPayroll Accrual Item` i
        join `tabPayroll Accrual` a on a.name = i.parent and i.parenttype = 'Payroll Accrual'
        join `tabEarning Deduction Kind` k on k.name = i.earning_kind
        where a.docstatus = 1 and a.organization = %(organization)s and i.employee = %(employee)s
          and a.pay_period = %(month)s and k.earning_class = 'accrual' and i.earning_kind not in %(benefits)s {conditions}""",
        {"organization": organization, "employee": employee, "month": month, "benefits": BENEFITS + ("vacation_comp", "severance_pay")},
    )
    return _dec(row[0][0]), bool(row[0][1])


def _max_base(month):
    from beeone_app.payroll.sick_insurance import rate_on

    return rate_on(get_last_day(month))["max_base"]


def earnings_rows(doc, sick=False, trip=False):
    """Rows of «Заробіток розрахункового періоду» (А2–А4, А7); the rows entered by hand are kept. A business trip
    counts 2 months and their working days without the days of absence (відрядження.md, А2–А4)."""
    manual = {str(getdate(r.month)): r for r in doc.get("earnings") or [] if r.get("is_manual") and r.get("month")}
    rows = []
    for month in period_months(doc.date_from, TRIP_MONTHS if trip else PERIOD_MONTHS):
        last = get_last_day(month)
        working = employment_days(doc.employee, month, last)
        if str(month) in manual:
            r = manual[str(month)]
            rows.append({"month": month, "earnings": _dec(r.earnings), "days": int(r.days or 0), "is_manual": 1, "note": r.get("note")})
            continue
        if not working:
            continue
        if not sick and not trip and month not in working:
            # № 100 п. 2: start with the first complete month; hiring on the first
            # scheduled working day also qualifies even when the 1st was a day off.
            first_worked = min(working)
            from beeone_app.payroll.employee_history import state_on
            from beeone_app.payroll.work_norm import day_hours

            state = state_on(doc.employee, first_worked)
            schedule = state and state.get("work_schedule")
            if not schedule or any(day_hours(schedule, d) > 0 for d in days_between(month, first_worked - timedelta(days=1))):
                continue
            working.update(days_between(month, first_worked - timedelta(days=1)))
        earnings, found = _month_earnings(doc.organization, doc.employee, month, sick)
        # a month without data (before the move from 1С, or not accrued yet) does not lower the average: no days until
        # its pay is entered by hand (А7)
        if trip:
            absent = absence_marks(doc.employee, month, last)
            days = len(schedule_days(doc.employee, sorted(d for d in working if d not in absent))) if found else 0
        else:
            days = len(working - unpaid_days(doc.employee, month, last)) if found else 0
        rows.append({"month": month, "earnings": earnings, "days": days, "is_manual": 0, "note": None if found else _(NO_DATA)})
    for row in rows:
        counted = row["earnings"]
        if sick:
            cap = _max_base(getdate(row["month"]))
            if cap:
                counted = min(counted, cap)
        row["counted"] = counted
    return rows


def missing_months(doc):
    return [getdate(r.month).strftime("%m.%Y") for r in doc.get("earnings") or [] if not r.get("is_manual") and r.get("note")]


def apply_average(doc, sick=False, trip=False):
    """Fill `earnings` and the totals of the period; returns the average daily pay."""
    rows = earnings_rows(doc, sick, trip)  # reads the rows entered by hand before the table is cleared
    doc.set("earnings", [])
    for row in rows:
        doc.append("earnings", {**row, "earnings": float(row["earnings"]), "counted": float(row["counted"])})
    months = [getdate(r.month) for r in doc.earnings]
    doc.period_from = months[0] if months else None
    doc.period_to = get_last_day(months[-1]) if months else None
    total = sum((_dec(r.counted) for r in doc.earnings), Decimal(0))
    days = sum(int(r.days or 0) for r in doc.earnings)
    doc.total_earnings = float(total)
    doc.total_days = days
    average = _cents(total / days) if days else Decimal(0)
    doc.average_daily = float(average)
    return average


# ---------------------------------------------------------------- А6: amounts by months


def _by_month(days):
    out = {}
    for day in days:
        out.setdefault(get_first_day(day), []).append(day)
    return out


def _distribute(rows, kind, days, daily, total):
    """Rows of the kind by months: days × daily, the cents of rounding in the last one (Σ = total)."""
    parts = sorted(_by_month(days).items())
    spent = Decimal(0)
    for index, (month, month_days) in enumerate(parts):
        amount = total - spent if index == len(parts) - 1 else _cents(daily * len(month_days))
        spent += amount
        rows.append({"month": month, "earning_kind": kind, "days": len(month_days), "amount": float(amount)})


def _organization(doc):
    if not doc.get("organization") and doc.get("employee"):
        doc.organization = frappe.db.get_value("Employee", doc.employee, "organization")


def calculate_vacation(doc):
    _organization(doc)
    days = list(days_between(doc.date_from, doc.date_to))
    doc.days = len(days)
    doc.set("distribution", [])
    if doc.vacation_kind not in PAID_VACATIONS:
        doc.set("earnings", [])
        doc.period_from = doc.period_to = None
        doc.total_earnings = doc.total_days = doc.average_daily = doc.amount = 0
        return
    average = apply_average(doc)
    total = _cents(average * len(days))
    doc.amount = float(total)
    rows = []
    if total:
        _distribute(rows, VACATION_PAY, days, average, total)
    for row in rows:
        doc.append("distribution", row)


def calculate_trip(doc):
    """Business trip (відрядження.md, А1–А5): the working days of the trip paid by the average of 2 months."""
    _organization(doc)
    days = list(days_between(doc.date_from, doc.date_to))
    working = schedule_days(doc.employee, days)
    doc.days, doc.working_days = len(days), len(working)
    average = apply_average(doc, trip=True)
    total = _cents(average * len(working))
    doc.amount = float(total)
    rows = []
    if total:
        _distribute(rows, TRIP_PAY, working, average, total)
    doc.set("distribution", [])
    for row in rows:
        doc.append("distribution", row)


def sick_percent(kind, years):
    """Percent of the average pay (лікарняний.md, «Види»): 100 for a work injury and maternity, else by the insured years."""
    if kind in ("work_injury", "maternity"):
        return Decimal(100)
    years = _dec(years)
    if years < 3:
        return Decimal(50)
    if years < 5:
        return Decimal(60)
    if years < 8:
        return Decimal(70)
    return Decimal(100)


def calculate_sick(doc):
    from beeone_app.payroll import sick_insurance as insurance
    from beeone_app.payroll.insurance import employment_on

    _organization(doc)
    # the reset on a changed employee or date comes first, then the defaults (and BeeOne's recent service) fill again
    insurance.check_service(doc)
    insurance.fill_defaults(doc)
    doc.flags.sick_limit_warnings = []
    privileged = insurance.eligible(doc)
    days = list(days_between(doc.date_from, doc.date_to))
    doc.days = len(days)
    if doc.get("care_for_chornobyl_child") and (doc.sick_kind != "illness" or not privileged
                                               or doc.sick_benefit_category != "chornobyl_child_care"):
        frappe.throw(_("The Chornobyl child benefit applies only to care for an affected child under 14"))
    employer = [] if doc.sick_kind == "maternity" or doc.get("care_for_chornobyl_child") else days[:EMPLOYER_DAYS]
    fund = days[len(employer):]
    doc.employer_days, doc.fund_days = len(employer), len(fund)
    percent = Decimal(100) if privileged else sick_percent(doc.sick_kind, int(_dec(doc.insurance_years)))
    if privileged:
        insurance.warn(doc, "Sick benefit category applies: payment is 100% regardless of service")
    doc.percent = float(percent)
    average = apply_average(doc, sick=True)
    last_month = get_last_day(add_months(get_first_day(doc.date_from), -1))
    max_base = insurance.rate_on(last_month)["max_base"]
    daily_cap = _cents(max_base / Decimal("30.44"))
    if average > daily_cap:
        average = daily_cap
        doc.average_daily = float(average)
        insurance.warn(doc, "Sick leave maximum SSC base limit applied")
    daily = average * percent / 100
    minimum = insurance.rate_on(doc.date_from)["min_base"]
    minimum_daily = _cents(minimum / Decimal("30.44"))
    if doc.sick_kind != "work_injury":
        if not doc.get("recent_service_confirmed"):
            insurance.warn(doc, *insurance.service_message(doc))
        elif _dec(doc.get("recent_insurance_months")) < 6:
            short_cap = _cents(minimum * (2 if doc.sick_kind == "maternity" else 1) / Decimal("30.44"))
            if daily > short_cap:
                daily = short_cap
                insurance.warn(doc, "Sick leave recent service maximum limit applied")
    if doc.sick_kind == "maternity" and employment_on(doc.employee, doc.date_from) == "main" and daily < minimum_daily:
        daily = minimum_daily
        insurance.warn(doc, "Maternity minimum benefit guarantee applied")
    employer_amount, fund_amount = _cents(daily * len(employer)), _cents(daily * len(fund))
    doc.employer_amount, doc.fund_amount = float(employer_amount), float(fund_amount)
    doc.amount = float(employer_amount + fund_amount)
    rows = []
    if employer_amount:
        _distribute(rows, SICK_EMPLOYER, employer, daily, employer_amount)
    if fund_amount:
        _distribute(rows, MATERNITY if doc.sick_kind == "maternity" else SICK_FUND, fund, daily, fund_amount)
    doc.set("distribution", [])
    for row in sorted(rows, key=lambda r: (r["month"], r["earning_kind"] != SICK_EMPLOYER)):
        doc.append("distribution", row)
    # A daily cap alone can exceed the monthly base in a 31-day month. The cap is shared by both payers.
    for month in {r.month for r in doc.distribution}:
        parts = [r for r in doc.distribution if r.month == month]
        total = sum((_dec(r.amount) for r in parts), Decimal(0))
        if total > max_base:
            used = Decimal(0)
            for index, row in enumerate(parts):
                value = max_base - used if index == len(parts) - 1 else _cents(_dec(row.amount) * max_base / total)
                row.amount = float(value)
                used += value
            insurance.warn(doc, "Sick leave maximum SSC base limit applied")
    doc.employer_amount = float(sum((_dec(r.amount) for r in doc.distribution if r.earning_kind == SICK_EMPLOYER), Decimal(0)))
    doc.fund_amount = float(sum((_dec(r.amount) for r in doc.distribution if r.earning_kind != SICK_EMPLOYER), Decimal(0)))
    doc.amount = float(_dec(doc.employer_amount) + _dec(doc.fund_amount))


# ---------------------------------------------------------------- checks shared by the documents


def check_dates(doc):
    if doc.date_from and doc.date_to and getdate(doc.date_from) > getdate(doc.date_to):
        frappe.throw(_("Дата початку пізніше за дату закінчення"))


def check_posting(doc):
    day = first_not_working(doc.employee, doc.date_from, doc.date_to)
    if day:
        title = frappe.db.get_value("Employee", doc.employee, "title") or doc.employee
        frappe.throw(_("Співробітник „{0}“ не працює на {1}").format(title, day.strftime("%d.%m.%Y")))
    other = overlapping(doc)
    if other:
        frappe.throw(_("Період перетинається з документом {0}").format(other))


def check_not_accrued(doc):
    """Cancel: the amounts of the document are not in a posted Payroll Accrual of its months yet."""
    months = sorted({getdate(r.month) for r in doc.get("distribution") or []})
    kinds = sorted({r.earning_kind for r in doc.get("distribution") or []})
    if not months:
        return
    found = frappe.db.sql(
        """select a.name from `tabPayroll Accrual` a
        join `tabPayroll Accrual Item` i on i.parent = a.name and i.parenttype = 'Payroll Accrual'
        where a.docstatus = 1 and a.organization = %s and i.employee = %s and a.pay_period in %s and i.earning_kind in %s limit 1""",
        (doc.organization, doc.employee, tuple(months), tuple(kinds)),
    )
    if found:
        frappe.throw(_("Суми вже нараховано документом {0}").format(found[0][0]))


def warn_missing(doc):
    months = missing_months(doc)
    if months:
        frappe.msgprint(_("Немає даних про заробіток за місяці: {0}").format(", ".join(months)), indicator="orange", alert=True)


# ---------------------------------------------------------------- the Payroll Accrual of a month


def accrual_rows(organization, employee, pay_period):
    """Rows of the posted vacations and sick leaves of the employee for the month: {earning_kind, qty (days), amount}."""
    month = get_first_day(getdate(pay_period))
    out = []
    for doctype in (VACATION, SICK, TRIP):
        if not frappe.db.table_exists(doctype):
            continue
        rows = frappe.db.sql(
            f"""select r.earning_kind, sum(r.days), sum(r.amount)
            from `tab{doctype}` d join `tabAbsence Month Amount` r on r.parent = d.name and r.parenttype = %s
            where d.docstatus = 1 and d.organization = %s and d.employee = %s and r.month = %s
            group by r.earning_kind""",
            (doctype, organization, employee, month),
        )
        out.extend({"earning_kind": kind, "qty": float(days or 0), "amount": float(amount or 0)} for kind, days, amount in rows)
    # the compensation of the unused vacation and the severance pay of a dismissal (T-2560)
    from beeone_app.payroll.vacation_balance import dismissal_rows

    out.extend(dismissal_rows(organization, employee, pay_period))
    return out
