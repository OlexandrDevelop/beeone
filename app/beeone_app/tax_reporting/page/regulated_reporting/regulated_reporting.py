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
    from beeone_app.tax_reporting.report.reporting_calendar import reporting_calendar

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
    from beeone_app.company.settings import get_setting

    today = getdate()
    organization = get_setting("default_organization") or (frappe.get_list("Organization", pluck="name", limit=1) or [None])[0]
    return {"organization": organization, "date_from": str(frappe.utils.add_months(today.replace(day=1), -3)),
            "date_to": str(frappe.utils.add_months(today, 2))}


@frappe.whitelist()
def obligations(organization, date_from, date_to, pending_only=0):
    """The rows of the workplace: deadline, report, period, state, sums, the report (when created) and what to do."""
    frappe.has_permission("Regulated Report", "read", throw=True)
    from beeone_app.company.settings import get_setting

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
            "before_beeone_app": int(bool(since and _period_end(row) < since)),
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
    from beeone_app.tax_reporting.forms.catalog import CATALOG, GROUPS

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
    from beeone_app.tax_reporting.data.report_kinds import periodicity_for

    kind = frappe.get_doc("Report Kind", report_kind)
    periodicity = periodicity or periodicity_for(kind.code or report_kind, organization)[0]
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


# ---------------------------------------------------------------- one window (user 2026-11-24: «все в одному вікні»)


@frappe.whitelist()
def overview(organization, year):
    """Everything of the year in one list: what has to be filed with the deadlines of the year (the calendar, the reports
    already created among them) and every other report of the organization of the year (any kind, any period)."""
    from datetime import date

    year = cint(year)
    rows = obligations(organization, str(date(year, 1, 1)), str(date(year, 12, 31)))
    out, seen = [], set()
    for r in rows["rows"]:
        r["source"] = "calendar"
        out.append(r)
        if r.get("report"):
            seen.add(r["report"])
    reports = frappe.get_list(
        "Regulated Report",
        filters={"organization": organization, "docstatus": ["!=", 2]},
        or_filters={"year": year, "filing_deadline": ["between", [date(year, 1, 1), date(year, 12, 31)]]},
        fields=["name", "report_kind", "periodicity", "year", "period_number", "period_from", "period_to", "status",
                "amount_to_pay", "amount_refund", "filing_deadline", "payment_deadline", "report_type", "filed_on"],
        order_by="filing_deadline desc, creation desc", limit_page_length=0)
    titles = dict(frappe.get_all("Report Kind", fields=["name", "title"], as_list=True))
    today = getdate()
    for r in reports:
        if r.name in seen:
            continue
        deadline = r.filing_deadline or r.period_to
        out.append({
            "source": "report", "deadline": str(deadline or ""), "days_left": (getdate(deadline) - today).days if deadline else None,
            "item": titles.get(r.report_kind, r.report_kind), "report_kind": r.report_kind, "periodicity": r.periodicity,
            "year": r.year, "period_number": r.period_number,
            "period_label": _period_label(r) if r.periodicity != "custom" else
            f"{frappe.utils.formatdate(r.period_from, 'dd.MM.yyyy')} — {frappe.utils.formatdate(r.period_to, 'dd.MM.yyyy')}",
            "report": r.name, "status": r.status or "draft", "amount_to_pay": flt(r.amount_to_pay),
            "amount_refund": flt(r.amount_refund), "payment_deadline": str(r.payment_deadline or ""),
            "report_type": r.report_type, "before_beeone_app": 0,
        })
    for r in out:
        if r.get("report"):
            r["filed_on"], r["dps_reg_number"], r["report_type"] = frappe.db.get_value(
                "Regulated Report", r["report"], ["filed_on", "dps_reg_number", "report_type"]) or (None, None, None)
    out.sort(key=lambda r: r.get("deadline") or "")
    return {"rows": out, "setup_missing": rows["setup_missing"]}


@frappe.whitelist()
def preview(report):
    """The form of the report on the screen (the same as the tab «Декларація» of the document) and what can be done."""
    from beeone_app.tax_reporting import view

    doc = frappe.get_doc("Regulated Report", report)
    doc.check_permission("read")
    filed = doc.status in FILED
    return {
        "name": doc.name, "html": view.render(doc), "status": doc.status, "docstatus": doc.docstatus,
        "title": frappe.db.get_value("Report Kind", doc.report_kind, "title"), "report_type": doc.report_type,
        "filed_on": str(doc.filed_on or ""), "dps_reg_number": doc.dps_reg_number,
        "can_fill": doc.docstatus == 0 and not filed, "can_file": not filed, "can_accept": doc.status in ("signed", "sent"),
        "can_correct": filed or doc.docstatus == 1,
        # electronic filing from the workplace: a report not sent yet, or refused by ДПС
        "can_send": doc.status not in ("sent", "accepted", "filed_elsewhere"),
        "send_problem": _send_problem(doc.organization),
    }


def _send_problem(organization):
    """Why the report cannot be signed and sent from HiveFirm now (no setting, another provider, no key); None if it can."""
    from beeone_app.tax_reporting import e_filing
    from beeone_app.tax_reporting.integrations import sign_service

    try:
        setting = e_filing.setting_of(organization)
        if not setting.get("key_file"):
            return {"text": _("У налаштуванні подання «{0}» не завантажено файл ключа КЕП").format(setting.name),
                    "setting": setting.name}
    except frappe.ValidationError as exc:
        frappe.clear_last_message()
        return {"text": str(exc), "setting": None}
    except sign_service.SignatureError as exc:
        return {"text": str(exc), "setting": None}
    return None


@frappe.whitelist()
def send_to_dps(report):
    """«Підписати й надіслати»: the report is signed by the КЕП of the organization on the server and sent to the
    Electronic cabinet of ДПС; the receipts come to «Підписані документи». The report is checked and the key read before
    the report is posted, so a missing key does not post it."""
    from beeone_app.tax_reporting import e_filing
    from beeone_app.tax_reporting.integrations import sign_service

    doc = frappe.get_doc("Regulated Report", report)
    doc.check_permission("submit")
    errors = [c for c in doc.get("checks") or [] if c.result == "Помилка"]
    if errors:
        frappe.throw(_("Звіт має помилки перевірки: виправте їх перед поданням ({0})").format(
            "; ".join(f"{c.check_code}: {c.message or c.check_text}" for c in errors[:5])))
    setting = e_filing.setting_of(doc.organization)
    try:
        sign_service.kep_key(setting)
    except sign_service.SignatureError as exc:
        frappe.throw(str(exc), title=_("Подання в ДПС"))
    if doc.docstatus == 0:
        doc.submit()
    journal = e_filing.submit("Regulated Report", doc.name)
    frappe.db.set_value("Regulated Report", doc.name, "filed_on", getdate(), update_modified=False)
    return {"journal": journal, "status": frappe.db.get_value(e_filing.JOURNAL, journal, "status"), **preview(doc.name)}


@frappe.whitelist()
def mark_filed(report, filed_on=None, dps_reg_number=None, accepted=0):
    """«Подано»: the report filed outside HiveFirm (the Electronic cabinet of ДПС, the site of the recipient, on paper) —
    the document is posted (the budget settlements) and gets the state «Надіслано» or «Прийнято», the date and the number
    of the receipt."""
    doc = frappe.get_doc("Regulated Report", report)
    doc.check_permission("write")
    errors = [c for c in doc.get("checks") or [] if c.result == "Помилка"]
    if errors and doc.status not in FILED:
        frappe.throw(_("Звіт має помилки перевірки: виправте їх перед поданням ({0})").format(
            "; ".join(f"{c.check_code}: {c.message or c.check_text}" for c in errors[:5])))
    if doc.docstatus == 0:
        doc.submit()
    doc.db_set({"status": "accepted" if cint(accepted) else "sent", "filed_on": getdate(filed_on) if filed_on else getdate(),
                "dps_reg_number": dps_reg_number or doc.get("dps_reg_number")})
    return preview(doc.name)


@frappe.whitelist()
def make_correcting(report):
    """«Уточнюючий»: a correcting report of the same kind and period, filled and checked."""
    doc = frappe.get_doc("Regulated Report", report)
    new = frappe.get_doc({
        "doctype": "Regulated Report", "organization": doc.organization, "report_kind": doc.report_kind,
        "periodicity": doc.periodicity, "year": doc.year, "period_number": doc.period_number,
        "period_from": doc.period_from if doc.periodicity == "custom" else None,
        "period_to": doc.period_to if doc.periodicity == "custom" else None,
        "report_type": "correcting", "original_report": doc.name, "posting_date": getdate(),
    })
    new.insert()
    new.fill_all()
    return new.name


@frappe.whitelist()
def fill_report(report):
    doc = frappe.get_doc("Regulated Report", report)
    doc.fill_all()
    return preview(doc.name)


@frappe.whitelist()
def print_html(report):
    """«Друк»: the report on its approved blank (the forms of 1С, tax_reporting/blanks), else the form of the screen."""
    from beeone_app.tax_reporting import view
    from beeone_app.tax_reporting.blanks import values

    doc = frappe.get_doc("Regulated Report", report)
    doc.check_permission("read")
    html = values.printable(doc)
    return {"html": html or view.render(doc), "blank": bool(html),
            "title": frappe.db.get_value("Report Kind", doc.report_kind, "title"), "name": doc.name}
