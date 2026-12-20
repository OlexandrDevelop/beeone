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
UNPAID_VACATIONS = ("unpaid", "unpaid_statutory", "maternity", "childcare")
VACATION_PAY = "vacation_pay"
SICK_EMPLOYER, SICK_FUND, MATERNITY = "sick_pay", "sick_pay_fund", "maternity_pay"
BENEFITS = (SICK_EMPLOYER, SICK_FUND, MATERNITY)
# T-2829: never in the average of a vacation, whatever the flag of the kind (ПКМУ № 100, п. 3); T-3041: the one-off bonus
# for the holidays and anniversaries is no pay of the calculation period either (п. 3: разові виплати)
AVERAGE_EXCLUDED = BENEFITS + ("vacation_comp", "severance_pay", "holiday_bonus")
BONUS_MONTHS = {"quarter": 3, "half_year": 6, "year": 12}
EMPLOYER_DAYS = 5
# T-2829: the employer pays the first 5 days only of an illness or an injury not at work (Закон № 1105-XIV); a work injury,
# the care of a sick child or family member and a quarantine are paid by the fund from the first day
EMPLOYER_KINDS = ("illness", "injury")
# the percent of these kinds depends on the insured years (лікарняний.md, «Види»)
SERVICE_KINDS = ("illness", "injury", "child_care", "family_care", "quarantine")
NO_DATA = "Немає нарахувань у BeeOne"
# T-2829 (лікарняний.md, «Ознаки видів і проводки»): the employer's days of a sick leave are other operating expenses, not
# the pay of labour (Інструкція № 291) — Дт 949 for the benefit and its ЄСВ, unless the row names its account (1С «Способ
# отражения» of the migrated rows)
EMPLOYER_SICK_ACCOUNT = "949"


def expense_account(row):
    """The expense account of an accrual row: the one of the row, else 949 for the employer's days of a sick leave."""
    account = row.get("expense_account")
    if not account and row.get("earning_kind") == SICK_EMPLOYER:
        account = EMPLOYER_SICK_ACCOUNT
    return account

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
    """Pay of the month (А3): the posted accruals. A sick leave counts the ЄСВ base kinds without the benefits (Порядок
    № 1266, п. 3); a vacation and a business trip (Порядок № 100, п. 3–4) leave out the benefits, the compensation, the
    severance pay and the kinds «Не враховувати в середньому»; the bonuses of a period come by `_bonus_shares`."""
    if sick:
        conditions, excluded = "and k.in_ssc_base = 1", BENEFITS
    else:
        conditions = "and coalesce(k.average_excluded, 0) = 0 and coalesce(k.bonus_period, '') = ''"
        excluded = AVERAGE_EXCLUDED
    row = frappe.db.sql(
        f"""select coalesce(sum(i.amount), 0), count(*)
        from `tabPayroll Accrual Item` i
        join `tabPayroll Accrual` a on a.name = i.parent and i.parenttype = 'Payroll Accrual'
        join `tabEarning Deduction Kind` k on k.name = i.earning_kind
        where a.docstatus = 1 and a.organization = %(organization)s and i.employee = %(employee)s
          and a.pay_period = %(month)s and k.earning_class = 'accrual' and i.earning_kind not in %(excluded)s {conditions}""",
        {"organization": organization, "employee": employee, "month": month, "excluded": excluded},
    )
    return _dec(row[0][0]), bool(row[0][1])


def bonus_months(pay_period, period):
    """First days of the months a bonus of the period («quarter», «half_year», «year») accrued in the month is for (T-2829,
    Порядок № 100, п. 4): the block of the calendar that ends with the month, else the block before it."""
    size = BONUS_MONTHS[period]
    month = get_first_day(getdate(pay_period))
    last = month if month.month % size == 0 else add_months(month, -((month.month % size) or size))
    return [add_months(last, -shift) for shift in range(size - 1, -1, -1)]


def _bonuses(organization, employee, first, last):
    """(pay month, amount, bonus_period) of the posted bonuses of a period accrued within the months."""
    return frappe.db.sql(
        """select a.pay_period, sum(i.amount), k.bonus_period
        from `tabPayroll Accrual Item` i
        join `tabPayroll Accrual` a on a.name = i.parent and i.parenttype = 'Payroll Accrual'
        join `tabEarning Deduction Kind` k on k.name = i.earning_kind
        where a.docstatus = 1 and a.organization = %(organization)s and i.employee = %(employee)s
          and a.pay_period between %(first)s and %(last)s and k.earning_class = 'accrual'
          and coalesce(k.average_excluded, 0) = 0 and coalesce(k.bonus_period, '') != ''
          and i.earning_kind not in %(excluded)s
        group by a.pay_period, k.bonus_period""",
        {"organization": organization, "employee": employee, "first": first, "last": last, "excluded": AVERAGE_EXCLUDED},
    )


def _bonus_shares(organization, employee, months):
    """{month: amount} of the bonuses of a quarter, half-year or year accrued in the months: each month of the period the
    bonus is for gets its 1/3, 1/6, 1/12 (the months outside the calculation period get nothing)."""
    shares = {}
    if not months:
        return shares
    for pay_period, amount, period in _bonuses(organization, employee, months[0], months[-1]):
        if period not in BONUS_MONTHS:
            continue
        size = BONUS_MONTHS[period]
        share = _cents(_dec(amount) / size)
        for index, month in enumerate(bonus_months(pay_period, period)):
            part = _dec(amount) - share * (size - 1) if index == size - 1 else share  # the cents of rounding in the last
            shares[month] = shares.get(month, Decimal(0)) + part
    return shares


# ---------------------------------------------------------------- А6а: the vacation pay of the days of a later month


def accrual_month(doc):
    """The month the whole vacation pay is accrued in (T-2829): of the document date, not later than of the start — the pay is
    paid 3 days before the vacation (ст. 115 КЗпП), PIT and military levy are withheld then (ПКУ 168.1.2)."""
    start = getdate(doc.date_from)
    posted = getdate(doc.posting_date) if doc.get("posting_date") else start
    return get_first_day(min(posted, start))


def _vacation_months():
    return frappe.db.table_exists(VACATION) and frappe.db.has_column(VACATION, "accrual_month")


def accrued_vacation_pay(organization, employee, month, exclude=None):
    """Vacation pay of the posted Payroll Accruals of the month (the document `exclude` left out)."""
    values = {"organization": organization, "employee": employee, "month": get_first_day(getdate(month)), "kind": VACATION_PAY}
    condition = ""
    if exclude:
        condition, values["exclude"] = "and a.name != %(exclude)s", exclude
    return _dec(frappe.db.sql(
        f"""select coalesce(sum(i.amount), 0) from `tabPayroll Accrual Item` i
        join `tabPayroll Accrual` a on a.name = i.parent and i.parenttype = 'Payroll Accrual'
        where a.docstatus = 1 and a.organization = %(organization)s and i.employee = %(employee)s
          and a.pay_period = %(month)s and i.earning_kind = %(kind)s {condition}""",
        values,
    )[0][0])


def vacation_shift(organization, employee, month, accrued=None, exclude=None):
    """ЄСВ base and the average of a month take the vacation pay by the months of the days (Інструкція № 449, розд. IV, п. 3):
    (deferred, carried) — the vacation pay accrued in the month for the days of later months, not more than the vacation pay
    accrued in the month (`accrued`, by default the posted one), and the pay of the days of the month accrued earlier
    (counted once its accrual is posted). Vacations posted before T-2829 (no accrual month) are accrued by months."""
    if not _vacation_months():
        return Decimal(0), Decimal(0)
    month = get_first_day(getdate(month))
    rows = frappe.db.sql(
        """select d.accrual_month, r.month, sum(r.amount)
        from `tabVacation` d join `tabAbsence Month Amount` r on r.parent = d.name and r.parenttype = 'Vacation'
        where d.docstatus = 1 and d.organization = %(organization)s and d.employee = %(employee)s
          and d.accrual_month is not null and r.month != d.accrual_month
          and (d.accrual_month = %(month)s or r.month = %(month)s)
        group by d.accrual_month, r.month""",
        {"organization": organization, "employee": employee, "month": month},
    )
    deferred = carried = Decimal(0)
    for accrued_in, days_in, amount in rows:
        if getdate(accrued_in) == month:
            deferred += _dec(amount)
        elif getdate(days_in) == month and accrued_vacation_pay(organization, employee, accrued_in, exclude) > 0:
            carried += _dec(amount)
    if deferred:
        accrued = accrued_vacation_pay(organization, employee, month, exclude) if accrued is None else _dec(accrued)
        deferred = min(deferred, max(accrued, Decimal(0)))
    return deferred, carried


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
        if found:
            deferred, carried = vacation_shift(doc.organization, doc.employee, month)
            earnings += carried - deferred
        rows.append({"month": month, "earnings": earnings, "days": days, "is_manual": 0, "note": None if found else _(NO_DATA)})
    if not sick:
        shares = _bonus_shares(doc.organization, doc.employee, [r["month"] for r in rows])
        for row in rows:
            if not row["is_manual"] and row["days"]:
                row["earnings"] += shares.get(row["month"], Decimal(0))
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
        doc.accrual_month = None
        doc.period_from = doc.period_to = None
        doc.total_earnings = doc.total_days = doc.average_daily = doc.amount = 0
        return
    doc.accrual_month = accrual_month(doc)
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
    if kind not in SERVICE_KINDS:
        return Decimal(100)
    years = _dec(years)
    if years < 3:
        return Decimal(50)
    if years < 5:
        return Decimal(60)
    if years < 8:
        return Decimal(70)
    return Decimal(100)


def primary_sick_leave(doc):
    """T-3032: the primary sick leave of a continuation (ЗУ № 1105-XIV ст. 22; Порядок № 1266): the link, or the one found
    by the number of the primary certificate. None for a primary sick leave."""
    name = doc.get("continuation_of")
    number = (doc.get("primary_certificate_number") or "").strip()
    if not name and not number:
        return None
    if not name:
        name = frappe.db.get_value("Sick Leave", {"certificate_number": number, "employee": doc.employee,
                                                   "docstatus": ["<", 2], "name": ["!=", doc.name or ""]}, "name")
        if not name:
            frappe.throw(_("Первинний листок {0} не знайдено: створіть його або приберіть номер первинного листка").format(number))
        doc.continuation_of = name
    primary = frappe.db.get_value("Sick Leave", name, ["name", "employee", "sick_kind", "date_from", "continuation_of",
                                                       "docstatus"], as_dict=True)
    if not primary or primary.docstatus == 2 or primary.name == doc.name:
        frappe.throw(_("Первинний листок {0} недоступний").format(name))
    if primary.employee != doc.employee or primary.sick_kind != doc.sick_kind:
        frappe.throw(_("Продовження має бути того самого працівника і виду, що первинний листок {0}").format(name))
    if (doc.docstatus == 1 or doc.flags.get("posting_continuation")) and primary.docstatus != 1:
        frappe.throw(_("Продовження проводиться лише після проведення первинного листка {0}").format(name))
    if primary.continuation_of:
        frappe.throw(_("Первинним вкажіть перший листок випадку, а не продовження {0}").format(name))
    if getdate(primary.date_from) >= getdate(doc.date_from):
        frappe.throw(_("Продовження має починатися після початку первинного листка {0}").format(name))
    return frappe.get_doc("Sick Leave", name)


def _continue_primary(doc, primary):
    """T-3032: a continuation takes the average pay, the period and the percent of the primary sick leave and pays the
    employer only the part of the first 5 days that the earlier sheets of the case did not use."""
    used = _dec(primary.employer_days)
    for row in frappe.get_all("Sick Leave", filters={"continuation_of": primary.name, "docstatus": ["<", 2],
                                                       "date_from": ["<", doc.date_from], "name": ["!=", doc.name or ""]},
                              fields=["employer_days"]):
        used += _dec(row.employer_days)
    doc.set("earnings", [])
    for r in primary.earnings:
        doc.append("earnings", {k: r.get(k) for k in ("month", "earnings", "days", "counted", "is_manual", "note")})
    doc.period_from, doc.period_to = primary.period_from, primary.period_to
    doc.total_earnings, doc.total_days = primary.total_earnings, primary.total_days
    doc.average_daily = primary.average_daily
    return max(EMPLOYER_DAYS - int(used), 0)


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
    if doc.get("care_for_chornobyl_child") and (doc.sick_kind not in ("illness", "child_care") or not privileged
                                               or doc.sick_benefit_category != "chornobyl_child_care"):
        frappe.throw(_("The Chornobyl child benefit applies only to care for an affected child under 14"))
    primary = primary_sick_leave(doc)
    left = _continue_primary(doc, primary) if primary else EMPLOYER_DAYS
    employer = days[:left] if doc.sick_kind in EMPLOYER_KINDS and not doc.get("care_for_chornobyl_child") else []
    fund = days[len(employer):]
    doc.employer_days, doc.fund_days = len(employer), len(fund)
    percent = Decimal(100) if privileged else sick_percent(doc.sick_kind, int(_dec(doc.insurance_years)))
    if primary:
        percent = _dec(primary.percent)
    if privileged:
        insurance.warn(doc, "Sick benefit category applies: payment is 100% regardless of service")
    doc.percent = float(percent)
    average = _dec(doc.average_daily) if primary else apply_average(doc, sick=True)
    last_month = get_last_day(add_months(get_first_day(primary.date_from if primary else doc.date_from), -1))
    max_base = insurance.rate_on(last_month)["max_base"]
    daily_cap = _cents(max_base / Decimal("30.44"))
    if average > daily_cap and not primary:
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
    max_base = insurance.rate_on(get_last_day(add_months(get_first_day(doc.date_from), -1)))["max_base"]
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
    if doc.get("accrual_month") and months:
        months = [get_first_day(getdate(doc.accrual_month))]  # T-2829: the whole vacation pay is in one month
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
        # T-2829: a vacation is accrued whole in its accrual month (А6а); the ones posted before it — by months
        month_of = "coalesce(d.accrual_month, r.month)" if doctype == VACATION and _vacation_months() else "r.month"
        rows = frappe.db.sql(
            f"""select r.earning_kind, sum(r.days), sum(r.amount)
            from `tab{doctype}` d join `tabAbsence Month Amount` r on r.parent = d.name and r.parenttype = %s
            where d.docstatus = 1 and d.organization = %s and d.employee = %s and {month_of} = %s
            group by r.earning_kind""",
            (doctype, organization, employee, month),
        )
        out.extend({"earning_kind": kind, "qty": float(days or 0), "amount": float(amount or 0)} for kind, days, amount in rows)
    # the compensation of the unused vacation and the severance pay of a dismissal (T-2560)
    from beeone_app.payroll.vacation_balance import dismissal_rows

    out.extend(dismissal_rows(organization, employee, pay_period))
    return out
