"""Reporting calendar from dated applicability conditions and actual obligations."""

from copy import deepcopy

REPORT = "Reporting Calendar"

KINDS = "Reports\nPayments\nCertificates"
STATUSES = "\nnot_created\ndraft\nfilled\nchecked\nsigned\nsent\naccepted\nrejected\noutdated"

FILTERS = [
    {"fieldname": "organizations", "label": "Organizations", "fieldtype": "MultiSelectList",
     "options": "Organization", "reqd": 1},
    {"fieldname": "date_from", "label": "Period From", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "date_to", "label": "Period To", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "kind", "label": "Kind", "fieldtype": "Select", "options": KINDS, "reqd": 1},
    {"fieldname": "pending_only", "label": "Pending Only", "fieldtype": "Check", "default": 1},
    {"fieldname": "status", "label": "Status", "fieldtype": "Select", "options": STATUSES},
]

COLUMNS = [
    {"fieldname": "deadline", "label": "Deadline", "fieldtype": "Date", "width": 110},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization", "width": 180},
    {"fieldname": "item", "label": "Report / Payment", "fieldtype": "Data", "width": 220},
    {"fieldname": "period_label", "label": "Period", "fieldtype": "Data", "width": 120},
    {"fieldname": "days_left", "label": "Days Left", "fieldtype": "Int", "width": 90},
    {"fieldname": "status", "label": "Status", "fieldtype": "Data", "width": 110},
    {"fieldname": "amount_due", "label": "Amount Due", "fieldtype": "Currency", "width": 130},
    {"fieldname": "payment_deadline", "label": "Payment Deadline", "fieldtype": "Date", "width": 130},
    {"fieldname": "certificate_valid_to", "label": "Certificate Valid To", "fieldtype": "Date",
     "width": 140},
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def _selection(value):
    import json
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            value = [v.strip() for v in value.split(",") if v.strip()]
    return value if isinstance(value, list) else [value] if value else []


# Ф3 «Рух грошових коштів», Ф4 «Власний капітал», Ф5 «Примітки» — only with the full form of the statements (НП(С)БО 1);
# the small and the micro forms are Ф1 and Ф2 only
FULL_FORM_ONLY = ("fin_cash_flow", "fin_equity", "fin_notes")


def _statement_form(organization, on_date):
    from beeone_app.ledger.policy import policy_on

    return (policy_on(organization, on_date) or {}).get("statement_form")


def _working_deadline(day):
    from datetime import timedelta
    from beeone_app.payroll.setup.work_schedules import predefined_schedule
    from beeone_app.payroll.work_norm import day_hours
    schedule = predefined_schedule()
    # Bound malformed calendars instead of looping forever on an empty schedule.
    for _ in range(370):
        working = day_hours(schedule, day) > 0 if schedule else day.weekday() < 5
        if working:
            return day
        day += timedelta(days=1)
    import frappe
    frappe.throw(frappe._("Work schedule has no working days"))


# the tab «Структура»: the obligations by deadline (the order of the report) or under the levels the user chooses
DIMENSIONS = (
    ("deadline", "Deadline"),
    ("organization", "Organization"),
    ("item", "Report / Payment"),
    ("status", "Status"),
)


def get_report_structure(filters=None):
    """The tab «Структура»: the obligations in deadline order (default) or under the levels the user chooses; no
    resources (one amount a row)."""
    from beeone_app.ledger.report import structure

    return structure.declare(DIMENSIONS, ["deadline"])


def _regroup(rows, levels):
    """The obligations under the levels the user chose, with the amount due of every group."""
    import frappe
    from beeone_app.ledger.report import structure

    dimensions = {
        "deadline": (lambda r: r["deadline"], lambda r: frappe.utils.formatdate(r["deadline"], "dd.mm.yyyy")),
        "organization": (lambda r: r["organization"], lambda r: r["organization"]),
        "item": (lambda r: r["item"] or "", lambda r: r["item"] or ""),
        "status": (lambda r: r["status"] or "", lambda r: frappe._(r["status"] or "")),
    }
    return structure.regroup(rows, levels, dimensions, {"amount_due": "sum"}, label_field="item", detail=True)


def execute(filters=None):
    """Real obligations from the dated policy/matrix, returns and budget entries.

    Periods are selected by deadline, including the preceding tax year. No
    certificate, payment amount or return status is manufactured.
    """
    from datetime import date, timedelta
    import calendar
    import frappe
    from frappe.utils import getdate, nowdate, cint, flt
    from beeone_app.company.policy import policy_on_date
    from beeone_app.company.tax_parameters import tax_parameter

    filters = frappe._dict(filters or {})
    today = getdate(nowdate())
    start = getdate(filters.date_from or today.replace(day=1))
    end = getdate(filters.date_to or frappe.utils.add_months(start, 2))
    if end < start or (end - start).days > 366:
        frappe.throw(frappe._("Invalid reporting period"))
    accessible = set(frappe.get_list("Organization", pluck="name", limit_page_length=0))
    requested = _selection(filters.organizations or filters.organization)
    if any(org not in accessible for org in requested):
        frappe.throw(frappe._("Not permitted"), frappe.PermissionError)
    orgs = requested or sorted(accessible)
    kinds = _selection(filters.kind) or ["Reports", "Payments", "Certificates"]
    statuses = _selection(filters.status)
    rows = []

    def append(row):
        deadline = getdate(row["deadline"])
        if not start <= deadline <= end:
            return
        if statuses and row["status"] not in statuses:
            return
        if cint(filters.get("pending_only", 1)) and row["status"] in ("accepted", "paid"):
            return
        row["days_left"] = (deadline - today).days
        row["deadline"] = deadline
        rows.append(row)

    report_kinds = [frappe.get_doc("Report Kind", name) for name in
                    frappe.get_list("Report Kind", filters={"is_submitted": 1}, pluck="name",
                                    limit_page_length=0)]
    for org in orgs:
        setting = frappe.get_list("Reporting Setting", filters={"organization": org, "disabled": 0},
                                  fields=["certificate_valid_to"], limit_page_length=1)
        if not setting:
            append(dict(deadline=start, organization=org, item="Налаштуйте подання",
                        period_label="", status="not_created", amount_due=0))
        elif "Certificates" in kinds and setting[0].certificate_valid_to:
            expiry = getdate(setting[0].certificate_valid_to)
            append(dict(deadline=expiry, organization=org, item="Сертифікат КЕП",
                        period_label="", status="expired" if expiry < today else "active",
                        certificate_valid_to=expiry, amount_due=0))
        if "Payments" in kinds:
            payments = frappe.get_list("Budget Settlement", filters={
                "organization": org, "payment_deadline": ["between", [start, end]],
            }, fields=["charge_kind", "tax_period", "payment_deadline", "accrued", "paid"],
                limit_page_length=0)
            totals = {}
            for payment in payments:
                key = (payment.charge_kind, payment.tax_period, payment.payment_deadline)
                totals[key] = totals.get(key, 0) + flt(payment.accrued) - flt(payment.paid)
            for (charge, period, deadline), balance in totals.items():
                append(dict(deadline=deadline, payment_deadline=deadline, organization=org,
                            item=frappe._(charge), period_label=str(period), amount_due=flt(balance, 2),
                            status="paid" if balance <= 0 else "not_created"))
        if "Reports" not in kinds:
            continue
        legal = frappe.db.get_value("Organization", org, "legal_entity_kind") == "legal_entity"
        for year in range(start.year - 1, end.year + 1):
            for month in range(1, 13):
                period_end = date(year, month, calendar.monthrange(year, month)[1])
                policy = policy_on_date(org, period_end)
                if not policy:
                    continue
                system = policy.tax_system
                regime = ("llc_general" if system == "general" else "llc_ep3") if legal else {
                    "general": "fop_general", "simplified_1": "fop_ep1", "simplified_2": "fop_ep2",
                    "simplified_3": "fop_ep3", "simplified_4": "fop_ep4",
                }.get(system)
                employees = frappe.get_list("Employee", filters={"organization": org},
                    fields=["hire_date", "dismissal_date"], limit_page_length=0)
                has_staff = any(e.hire_date and getdate(e.hire_date) <= period_end
                                and (not e.dismissal_date or getdate(e.dismissal_date) >= period_end)
                                for e in employees)
                for kind in report_kinds:
                    applicable = [r for r in kind.get("conditions") or [] if r.regime == regime
                        and r.vat_payer in ("Байдуже", "Так" if policy.vat_payer else "Ні")
                        and r.has_employees in ("Байдуже", "Так" if has_staff else "Ні")]
                    if applicable and kind.code in FULL_FORM_ONLY and _statement_form(org, period_end) != "full":
                        applicable = []
                    frequencies = {r.periodicity for r in applicable}
                    if applicable and kind.code == "vat_return":
                        frequencies = {policy.vat_return_periodicity or "month"}
                    if applicable and kind.code == "profit_return":
                        from beeone_app.ledger.report.tax_differences_report.tax_differences_report import previous_year_income
                        threshold = tax_parameter("profit_return_quarterly_threshold", org, period_end)
                        if threshold is not None and previous_year_income(org, year) <= flt(threshold):
                            frequencies = {"year"}
                    for periodicity in sorted(frequencies):
                        length = {"month": 1, "quarter": 3, "half_year": 6, "nine_months": 9,
                                  "year": 12}.get(periodicity)
                        if not length or month % length:
                            continue
                        days = tax_parameter("deadline_days", org, period_end)
                        deadline = _working_deadline(period_end + timedelta(days=cint(
                            (40 if kind.code == "vat_return" and periodicity == "quarter" else
                             60 if kind.code == "profit_return" and periodicity == "year" else
                             40 if kind.code == "ep_fop" and periodicity == "quarter" else
                             kind.deadline_days) if days is None else days)))
                        if not start <= deadline <= end:
                            continue
                        number = month // length
                        found = frappe.get_list("Regulated Report", filters={
                            "organization": org, "report_kind": kind.name, "year": year,
                            "period_number": number, "periodicity": periodicity, "docstatus": ["!=", 2],
                            "status": ["!=", "outdated"],
                        }, fields=["name", "status", "amount_to_pay"], order_by="creation desc",
                            limit_page_length=1)
                        report = found[0] if found else frappe._dict(status="not_created", amount_to_pay=0)
                        append(dict(deadline=deadline, organization=org, item=kind.title,
                                    report_kind=kind.name, report=report.name, period_label=f"{year}/{number}",
                                    periodicity=periodicity, year=year, period_number=number,
                                    status=report.status, amount_due=flt(report.amount_to_pay),
                                    payment_deadline=_working_deadline(deadline + timedelta(days=cint(kind.payment_days)))
                                    if kind.payment_days is not None else None))
    rows = sorted(rows, key=lambda r: (r["deadline"], r["organization"], r["item"]))
    from beeone_app.ledger.report import structure

    report = get_report_structure(filters)
    settings = structure.settings_of(REPORT)
    levels = structure.chosen_levels(report, settings)
    if levels:
        rows = _regroup(rows, levels)
    return structure.stack(get_columns(), rows, report, settings)
