# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Регламентована звітність» — the workplace of the regulated reports (user 2026-11-24: very convenient, works
perfectly): the obligations of the organization for the period (the reporting calendar: which reports, for which
periods, by which deadlines, in which state), one action a row (create and fill / open) and «Заповнити все за період»
that creates and fills every report not yet filed."""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

FILED = ("signed", "sent", "accepted", "filed_elsewhere")


def _calendar(organization, date_from, date_to, pending_only):
    from hivefirm.tax_reporting.report.reporting_calendar import reporting_calendar

    # the calendar takes at most a year at once
    start, end, rows = getdate(date_from), getdate(date_to), []
    while start <= end:
        stop = min(end, frappe.utils.add_days(start, 364))
        result = reporting_calendar.execute(frappe._dict(
            organizations=[organization], date_from=start, date_to=stop, kind="Reports", pending_only=pending_only,
        ))
        rows += [r for r in (result[1] if isinstance(result, (list, tuple)) else []) if isinstance(r, dict)]
        start = frappe.utils.add_days(stop, 1)
    return rows


@frappe.whitelist()
def defaults():
    from hivefirm.company.settings import get_setting

    today = getdate()
    organization = get_setting("default_organization") or (frappe.get_list("Organization", pluck="name", limit=1) or [None])[0]
    return {"organization": organization, "date_from": str(frappe.utils.add_months(today.replace(day=1), -3)),
            "date_to": str(frappe.utils.add_months(today, 2))}


@frappe.whitelist()
def obligations(organization, date_from, date_to, pending_only=0):
    """The rows of the workplace: deadline, report, period, state, sums, the report (when created) and what to do."""
    frappe.has_permission("Regulated Report", "read", throw=True)
    from hivefirm.company.settings import get_setting

    # the reports of the periods before HiveFirm were filed by the previous program (1С)
    since = get_setting("regulated_reporting_from")
    since = getdate(since) if since else None
    rows, setup = [], False
    for row in _calendar(organization, date_from, date_to, cint(pending_only)):
        if not row.get("report_kind"):
            # «Налаштуйте подання»: the organization has no filing settings (one notice, not one per year)
            setup = True
            continue
        report = row.get("report")
        values = frappe.db.get_value("Regulated Report", report, ["amount_to_pay", "amount_refund", "status"], as_dict=True) \
            if report else None
        rows.append({
            "deadline": str(row["deadline"]), "days_left": row.get("days_left"), "item": row.get("item"),
            "report_kind": row["report_kind"], "periodicity": row.get("periodicity"), "year": row.get("year"),
            "period_number": row.get("period_number"), "period_label": _period_label(row),
            "report": report,
            "status": (values or {}).get("status") or ("filed_elsewhere" if since and _period_end(row) < since else "not_created"),
            "amount_to_pay": flt((values or {}).get("amount_to_pay")), "amount_refund": flt((values or {}).get("amount_refund")),
            "payment_deadline": str(row.get("payment_deadline") or ""),
            "before_hivefirm": int(bool(since and _period_end(row) < since)),
        })
    rows.sort(key=lambda r: r["deadline"])
    return {"rows": rows, "setup_missing": setup}


def _period_end(row):
    import calendar
    from datetime import date

    year, number = cint(row.get("year")), cint(row.get("period_number")) or 1
    span = {"month": 1, "quarter": 3, "half_year": 6, "nine_months": 9, "year": 12}.get(row.get("periodicity"), 12)
    month = span if span >= 6 else number * span
    return date(year, month, calendar.monthrange(year, month)[1])


MONTHS = ("січень", "лютий", "березень", "квітень", "травень", "червень", "липень", "серпень", "вересень", "жовтень",
          "листопад", "грудень")


def _period_label(row):
    periodicity, year, number = row.get("periodicity"), row.get("year"), cint(row.get("period_number"))
    if periodicity == "month" and 1 <= number <= 12:
        return f"{MONTHS[number - 1]} {year}"
    if periodicity == "quarter":
        return f"{number} квартал {year}"
    if periodicity == "half_year":
        return f"I півріччя {year}"
    if periodicity == "nine_months":
        return f"9 місяців {year}"
    if periodicity == "year":
        return f"{year} рік"
    return row.get("period_label") or ""


def _create(organization, report_kind, periodicity, year, period_number):
    doc = frappe.get_doc({
        "doctype": "Regulated Report", "organization": organization, "report_kind": report_kind,
        "periodicity": periodicity, "year": cint(year), "period_number": cint(period_number),
        "report_type": "original", "posting_date": getdate(),
    })
    doc.insert()
    return doc


@frappe.whitelist()
def create_and_fill(organization, report_kind, periodicity, year, period_number, report=None):
    """The row's report filled and checked (created first when there is none); returns its name."""
    doc = frappe.get_doc("Regulated Report", report) if report else _create(
        organization, report_kind, periodicity, year, period_number)
    if doc.docstatus == 0 and doc.status not in FILED:
        doc.fill_all()
    return doc.name


@frappe.whitelist()
def fill_period(organization, date_from, date_to):
    """«Заповнити все за період»: every report of the period not yet filed is created / refilled and checked; an error
    of one report does not stop the others."""
    done, failed = [], []
    for row in obligations(organization, date_from, date_to, 1)["rows"]:
        if row["status"] in FILED:
            continue  # including the reports filed by the previous program
        savepoint = "rr_fill"
        frappe.db.savepoint(savepoint)
        try:
            done.append(create_and_fill(organization, row["report_kind"], row["periodicity"], row["year"],
                                        row["period_number"], row.get("report")))
        except Exception as e:
            frappe.db.rollback(save_point=savepoint)
            frappe.local.message_log = []
            failed.append({"item": row["item"], "period": row["period_label"], "error": str(e)[:300]})
    return {"done": done, "failed": failed}


# ---------------------------------------------------------------- «Усі звіти»: every report of the user's 1С


@frappe.whitelist()
def catalog(organization=None):
    """The groups of 1С with their reports: the kind of HiveFirm (its periodicity, how many reports the organization has,
    the last one) or where the report is now / why it is not filed."""
    frappe.has_permission("Regulated Report", "read", throw=True)
    from hivefirm.tax_reporting.forms.catalog import CATALOG, GROUPS

    kinds = {k.name: k for k in frappe.get_all("Report Kind", fields=["name", "code", "title", "periodicity", "recipient",
                                                                      "is_active", "deletion_mark"])}
    by_code = {k.code: k for k in kinds.values()}
    groups = {g: [] for g in GROUPS}
    for group, title, _source, code, note, route in CATALOG:
        kind = by_code.get(code) if code else None
        item = {"title": title, "note": note, "route": route, "kind": kind.name if kind else None,
                "kind_title": kind.title if kind else None, "periodicity": kind.periodicity if kind else None,
                "recipient": kind.recipient if kind else None, "count": 0, "last": None}
        if kind and organization:
            reports = frappe.get_list("Regulated Report", filters={"organization": organization, "report_kind": kind.name,
                                                                   "docstatus": ["!=", 2]},
                                      fields=["name", "status", "period_from", "period_to", "year", "period_number",
                                              "periodicity"], order_by="period_to desc, creation desc", limit_page_length=0)
            item["count"] = len(reports)
            if reports:
                last = reports[0]
                item["last"] = {"name": last.name, "status": last.status, "period_label": _period_label(last) or
                                f"{frappe.utils.formatdate(last.period_from)} — {frappe.utils.formatdate(last.period_to)}"}
        groups[group].append(item)
    return [{"group": g, "items": groups[g]} for g in GROUPS if groups[g]]


@frappe.whitelist()
def create_report(organization, report_kind, periodicity=None, year=None, period_number=None, period_from=None,
                  period_to=None, report_type="original"):
    """A report of any kind for any period, filled and checked at once (the dialog «Створити звіт» of «Усі звіти»)."""
    frappe.has_permission("Regulated Report", "create", throw=True)
    kind = frappe.get_doc("Report Kind", report_kind)
    periodicity = periodicity or kind.periodicity
    values = {"doctype": "Regulated Report", "organization": organization, "report_kind": report_kind,
              "periodicity": periodicity, "report_type": report_type or "original", "posting_date": getdate()}
    if periodicity == "custom":
        values.update(period_from=getdate(period_from), period_to=getdate(period_to), year=getdate(period_from).year)
    else:
        values.update(year=cint(year), period_number=cint(period_number) or 1)
    doc = frappe.get_doc(values)
    doc.insert()
    doc.fill_all()
    return doc.name
