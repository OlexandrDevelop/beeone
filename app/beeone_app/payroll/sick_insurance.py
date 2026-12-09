"""T-2587: dated sick benefit evidence and insured service (лікарняний.md)."""

from datetime import date, timedelta
from decimal import Decimal

from dateutil.relativedelta import relativedelta
import frappe
from frappe import _
from frappe.utils import add_months, cint, flt, get_first_day, get_last_day, getdate

CATEGORIES = (
    "chornobyl_1_3", "chornobyl_child_care", "war_veteran", "dignity_victim",
    "fallen_veteran_family", "fallen_defender_family", "nazi_victim", "rehabilitated", "donor",
)
DONOR_CUTOFF = date(2026, 1, 26)
RECENT_MONTHS = 12
SHORT_SERVICE_MONTHS = 6
UNVERIFIED_MESSAGE = "Verify insured months in the previous year against the insured persons registry"
SHORT_SERVICE_MESSAGE = ("BeeOne data show {0} insured months in the last 12 months. Verify against the insured persons "
                         "registry (service at previous employers) and tick the confirmation")


def validate_benefit(category, evidence, start, end):
    if not category:
        return
    if category not in CATEGORIES or not evidence or not str(evidence).strip() or not start:
        frappe.throw(_("Sick benefit category requires a valid kind, evidence and start date"))
    start = getdate(start)
    end = getdate(end) if end else date.max
    if end < start:
        frappe.throw(_("Sick benefit end date precedes its start date"))
    if category == "donor" and (start >= DONOR_CUTOFF or end >= start + relativedelta(years=1)):
        frappe.throw(_("Donor entitlement must start before 26.01.2026 and last no longer than one year"))


def validate_individual(doc):
    for field, maximum in (("insurance_prior_years", None), ("insurance_prior_months", 11), ("insurance_prior_days", 29)):
        value = Decimal(str(doc.get(field) or 0))
        if not value.is_finite() or value < 0 or (maximum is not None and value > maximum) or value != int(value):
            frappe.throw(_("Prior insurance service must contain whole years, months 0–11 and days 0–29"))
    seen = []
    for row in doc.get("sick_benefits") or []:
        if not row.category:
            frappe.throw(_("Sick benefit category requires a valid kind, evidence and start date"))
        validate_benefit(row.category, row.evidence, row.valid_from, row.valid_to)
        start, end = getdate(row.valid_from), getdate(row.valid_to) if row.valid_to else date.max
        if any(kind == row.category and start <= b and end >= a for kind, a, b in seen):
            frappe.throw(_("Sick benefit periods for the same category must not overlap"))
        seen.append((row.category, start, end))


def working_intervals(employee, end):
    """Merged working intervals of the HR history up to ``end``: no gaps between dismissal and rehire, the day of
    dismissal included."""
    from beeone_app.payroll.employee_history import history

    records = history(employee)
    intervals = []
    for index, row in enumerate(records):
        if not row.is_working:
            continue
        start = getdate(row.period)
        stop = end
        if index + 1 < len(records):
            following = records[index + 1]
            stop = min(stop, getdate(following.period) - timedelta(days=bool(following.is_working)))
        if start > stop:
            continue
        if intervals and start <= intervals[-1][1] + timedelta(days=1):
            intervals[-1] = (intervals[-1][0], max(stop, intervals[-1][1]))
        else:
            intervals.append((start, stop))
    return intervals


def insurance_years(employee, on_date, individual):
    """Full insured years; merge continuous HR intervals, exclude the day of illness."""
    intervals = working_intervals(employee, getdate(on_date) - timedelta(days=1))
    months = int(individual.get("insurance_prior_years") or 0) * 12 + int(individual.get("insurance_prior_months") or 0)
    days = int(individual.get("insurance_prior_days") or 0)
    for start, stop in intervals:
        part = relativedelta(stop + timedelta(days=1), start)
        months += part.years * 12 + part.months
        days += part.days
    return (months + days // 30) // 12


def recent_insured_months(employee, on_date):
    """Insured months of the 12 calendar months before the month of ``on_date`` by BeeOne data (лікарняний.md).

    All Employee records of the same individual are taken. A month the employee is in a posted Payroll Accrual of
    (an accrual or a contribution row) is decided by the payroll: it counts with a positive contribution (ЄСВ) row.
    A month without such payroll (before BeeOne, migrated without accruals, not accrued yet) is decided by the HR
    history: it counts when the employee worked at least one day of it. Service at previous employers is not known.
    """
    first = get_first_day(add_months(getdate(on_date), -RECENT_MONTHS))
    last = get_first_day(getdate(on_date)) - timedelta(days=1)
    individual = frappe.db.get_value("Employee", employee, "individual")
    employees = frappe.get_all("Employee", filters={"individual": individual}, pluck="name") if individual else []
    employees = sorted(set(employees) | {employee})
    in_payroll, insured = set(), set()
    for table, contribution in (("Payroll Accrual Item", False), ("Payroll Accrual Contribution", True)):
        rows = frappe.db.sql(
            f"""select a.pay_period, r.amount from `tabPayroll Accrual` a
            join `tab{table}` r on r.parent = a.name and r.parenttype = 'Payroll Accrual'
            where a.docstatus = 1 and r.employee in %s and a.pay_period between %s and %s""",
            (tuple(employees), first, last),
        )
        for period, amount in rows:
            month = get_first_day(getdate(period))
            in_payroll.add(month)
            if contribution and Decimal(str(amount or 0)) > 0:
                insured.add(month)
    intervals = [i for name in employees for i in working_intervals(name, last)]
    count = 0
    for index in range(RECENT_MONTHS):
        month = add_months(first, index)
        if month in in_payroll:
            count += month in insured
        else:
            month_end = get_last_day(month)
            count += any(start <= month_end and stop >= month for start, stop in intervals)
    return count


def fill_recent_service(doc):
    """The insured months of the last year from BeeOne data; 6 and more confirm the service without the registry.

    The accountant's values win: a tick set by hand, or months typed differently from the last BeeOne number, are
    kept until the employee or the illness date changes. A BeeOne tick is recalculated on every save.
    """
    computed = recent_insured_months(doc.employee, doc.date_from)
    previous = doc.get("recent_service_computed")
    doc.recent_service_computed = computed
    doc.flags.recent_service_checked = True
    if not doc.flags.get("recent_service_reset"):
        if doc.get("recent_service_confirmed") and not doc.get("recent_service_auto"):
            return
        months = flt(doc.get("recent_insurance_months"))
        if months and months != flt(previous):
            doc.recent_service_auto = 0
            return
    doc.recent_insurance_months = computed
    doc.recent_service_confirmed = doc.recent_service_auto = int(computed >= SHORT_SERVICE_MONTHS)


def service_message(doc):
    """The reason posting waits for the registry check: precise when BeeOne counted the months."""
    if doc.flags.get("recent_service_checked"):
        return SHORT_SERVICE_MESSAGE, (cint(doc.get("recent_service_computed")),)
    if doc.get("employee") and doc.get("date_from") and frappe.db.exists("Employee", doc.employee):
        # posting: the draft calculation did not run in this request
        return SHORT_SERVICE_MESSAGE, (recent_insured_months(doc.employee, doc.date_from),)
    return UNVERIFIED_MESSAGE, ()


def fill_defaults(doc):
    if not doc.employee or not doc.date_from or doc.docstatus != 0:
        return
    fill_recent_service(doc)
    individual_name = frappe.db.get_value("Employee", doc.employee, "individual")
    if not individual_name:
        return
    person = frappe.get_doc("Individual", individual_name)
    if not doc.get("insurance_manual"):
        doc.insurance_years = insurance_years(doc.employee, doc.date_from, person)
    if not doc.get("benefit_manual"):
        for field in ("sick_benefit_category", "sick_benefit_evidence", "sick_benefit_from", "sick_benefit_to"):
            doc.set(field, None)
        day = getdate(doc.date_from)
        rows = [r for r in person.get("sick_benefits") or []
                if getdate(r.valid_from) <= day <= (getdate(r.valid_to) if r.valid_to else date.max)
                and (r.category != "chornobyl_child_care" or doc.get("care_for_chornobyl_child"))]
        if rows:
            row = sorted(rows, key=lambda r: (getdate(r.valid_from), r.category), reverse=True)[0]
            doc.sick_benefit_category, doc.sick_benefit_evidence = row.category, row.evidence
            doc.sick_benefit_from, doc.sick_benefit_to = row.valid_from, row.valid_to
    doc.insurance_initialized = 1


def eligible(doc):
    category = doc.get("sick_benefit_category")
    validate_benefit(category, doc.get("sick_benefit_evidence"), doc.get("sick_benefit_from"), doc.get("sick_benefit_to"))
    if not category:
        return False
    day = getdate(doc.date_from)
    if not getdate(doc.sick_benefit_from) <= day <= (getdate(doc.sick_benefit_to) if doc.sick_benefit_to else date.max):
        frappe.throw(_("Sick benefit evidence is not valid on the illness date"))
    if category == "chornobyl_child_care" and not doc.get("care_for_chornobyl_child"):
        frappe.throw(_("The Chornobyl child benefit applies only to care for an affected child under 14"))
    return True


def rate_on(on_date):
    """A precise date, not rate_for_month's end-of-month lookup; fail closed on missing history."""
    rows = frappe.get_all("Earning Deduction Rate", filters={
        "parent": "ssc", "parenttype": "Earning Deduction Kind", "valid_from": ["<=", getdate(on_date)]},
        fields=["min_base", "max_base"], order_by="valid_from desc", limit_page_length=1)
    if not rows or any(Decimal(str(rows[0].get(k) or 0)) <= 0 for k in ("min_base", "max_base")):
        frappe.throw(_("Sick leave requires positive historical minimum wage and maximum SSC base on {0}").format(on_date))
    return {k: Decimal(str(rows[0][k])) for k in ("min_base", "max_base")}


def check_service(doc):
    old = doc.get_doc_before_save()
    if old and (old.employee != doc.employee or str(old.date_from) != str(doc.date_from)):
        doc.recent_service_confirmed = doc.recent_service_auto = 0
        doc.flags.recent_service_reset = True
    years = Decimal(str(doc.get("insurance_years") or 0))
    months = Decimal(str(doc.get("recent_insurance_months") or 0))
    if not years.is_finite() or years < 0 or not months.is_finite() or not 0 <= months <= 12:
        frappe.throw(_("Insurance years must be non-negative and recent insured months must be between 0 and 12"))


def warn(doc, message, args=()):
    doc.flags.setdefault("sick_limit_warnings", []).append(message.format(*args))
    frappe.msgprint(_(message).format(*args), indicator="orange", alert=True)
