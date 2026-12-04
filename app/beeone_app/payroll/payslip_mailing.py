# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payslips sent to the employees by e-mail after the month is counted (T-2592, ст. 110 КЗпП).

One action — «Надіслати розрахункові листки» of the workplace «Зарплата» or of a posted «Нарахування зарплати» — puts
into the mail queue of the site one letter an employee: one recipient (the e-mail of the card, else the first e-mail of
the individual), one PDF with the own sheet of the month and nothing of the others. Every sending is a row of the
journal «Надсилання розрахункових листків» (Payslip Mailing): to whom, when, by whom, the state of the letter and the
error. The employees without an e-mail are listed back and not sent. docs/зарплата/звіт-розрахунковий-листок.md
"""

import frappe
from frappe import _
from frappe.utils import escape_html, get_first_day, getdate, now_datetime

MAILING = "Payslip Mailing"
ACCRUAL = "Payroll Accrual"
SEND_ROLES = ("Бухгалтер", "Бухгалтер із зарплати", "Головний бухгалтер", "Адміністратор", "System Manager")
PAGE_SIZE = "A5"
# more letters than this are made by a background job: a PDF an employee takes a second
BACKGROUND_FROM = 20
MONTHS = ("січень", "лютий", "березень", "квітень", "травень", "червень", "липень", "серпень", "вересень", "жовтень",
          "листопад", "грудень")
QUEUE_STATUS = {"Sent": "sent", "Error": "error", "Partially Sent": "error"}


def _period(value):
    return get_first_day(getdate(value))


def _month_label(period):
    return f"{MONTHS[period.month - 1]} {period.year}"


def _list(value):
    if value is None or value == "":
        return None
    value = frappe.parse_json(value) if isinstance(value, str) else value
    return [value] if isinstance(value, str) else list(value)


def can_send(user=None):
    user = user or frappe.session.user
    return user == "Administrator" or bool(set(SEND_ROLES) & set(frappe.get_roles(user)))


def _check_send(organization):
    if not can_send():
        frappe.throw(_("Надсилати розрахункові листки може бухгалтер"), frappe.PermissionError)
    if frappe.session.user != "Administrator" and not frappe.has_permission("Organization", "read", organization):
        frappe.throw(_("Not permitted"), frappe.PermissionError)


def employee_email(employee):
    """The e-mail of the payslips: the field of the card, else the first e-mail of the individual's contact info."""
    from beeone_app.counterparties.contact_info import main_value

    info = frappe.db.get_value("Employee", employee, ["email", "individual"], as_dict=True) or frappe._dict()
    email = (info.email or "").strip()
    if not email and info.individual:
        email = (main_value("individual", info.individual, "email") or "").strip()
    return email


def recipients(organization, period, employees=None):
    """The employees of the month (with records in the accruals or settlements register; `employees` narrows them) with
    their e-mail; an address given to several persons is marked `shared` and never used."""
    from beeone_app.payroll.report.payslip.payslip import employees_with_records

    period = _period(period)
    names = employees_with_records(organization, period)
    if employees is not None:
        wanted = set(employees)
        names = [n for n in names if n in wanted]
    out, persons = [], {}
    for name in names:
        info = frappe.db.get_value("Employee", name, ["title", "individual"], as_dict=True) or frappe._dict()
        email = employee_email(name)
        out.append(frappe._dict(employee=name, title=info.title or name, individual=info.individual, email=email))
        if email:
            persons.setdefault(email.lower(), set()).add(info.individual or name)
    for row in out:
        row.shared = bool(row.email) and len(persons[row.email.lower()]) > 1
    return out


def _outgoing_account():
    from frappe.email.doctype.email_account.email_account import EmailAccount

    return EmailAccount.find_outgoing(match_by_doctype=MAILING)


def payslip_pdf(organization, employee, period):
    """(file name, PDF) of the own sheet of the employee for the month, without the employer's contributions — the
    variant «Листок для співробітника»."""
    from beeone_app.payroll.report.payslip import payslip_print
    from beeone_app.payroll.report.payslip.payslip_data import get_payslip

    sheet = get_payslip(organization, employee, period, False)
    html = payslip_print.render_html([sheet], organization, period)
    number = frappe.db.get_value("Employee", employee, "employee_number") or employee
    return f"payslip_{period:%Y-%m}_{number}.pdf", payslip_print.to_pdf(html, PAGE_SIZE)


def _letter(organization, employee, period):
    """Subject and body of the letter, always in Ukrainian."""
    individual = frappe.db.get_value("Employee", employee, "individual")
    person = (frappe.db.get_value("Individual", individual, "full_name") if individual else None) \
        or frappe.db.get_value("Employee", employee, "title") or employee
    company = frappe.db.get_value("Organization", organization, "title") or organization
    month = _month_label(period)
    subject = f"Розрахунковий листок за {month}"
    message = (f"<p>Шановний(-а) {escape_html(person)}!</p>"
               f"<p>У вкладенні — ваш розрахунковий листок за {escape_html(month)} ({escape_html(company)}): "
               "складові заробітної плати, утримання і сума до виплати (ст. 110 КЗпП України).</p>"
               "<p>Лист надіслано автоматично. З питань щодо розрахунку зверніться до бухгалтерії.</p>")
    return subject, message


def send_one(organization, period, row, user=None):
    """Queue the letter of one employee and write its journal row; an error stays in the row and does not stop the
    others. Returns the row of the journal."""
    period = _period(period)
    log = frappe.get_doc({
        "doctype": MAILING, "organization": organization, "pay_period": period, "employee": row.employee,
        "email": row.email, "sent_on": now_datetime(), "sent_by": user or frappe.session.user, "status": "queued",
    })
    log.flags.from_mailing = True
    log.insert(ignore_permissions=True)
    savepoint = "payslip_mailing"
    frappe.db.savepoint(savepoint)
    try:
        if row.get("shared"):
            frappe.throw(_("Адресу {0} вказано для кількох осіб: листок не надіслано, щоб не розкрити чужі дані")
                         .format(row.email))
        if not frappe.utils.validate_email_address(row.email):
            frappe.throw(_("Некоректна адреса електронної пошти: {0}").format(row.email))
        fname, pdf = payslip_pdf(organization, row.employee, period)
        subject, message = _letter(organization, row.employee, period)
        queue = frappe.sendmail(
            recipients=[row.email], subject=subject, message=message,
            attachments=[{"fname": fname, "fcontent": pdf}],
            reference_doctype=MAILING, reference_name=log.name, add_unsubscribe_link=0, delayed=True,
        )
        if not queue:
            frappe.throw(_("Лист не поставлено в чергу: адресу {0} виключено з розсилок").format(row.email))
        log.db_set({"email_queue": queue.name}, update_modified=False)
    except Exception as error:
        frappe.db.rollback(save_point=savepoint)
        frappe.clear_last_message()
        text = str(error) or error.__class__.__name__
        log.db_set({"status": "error", "error": frappe.utils.strip_html(text)[:1000]}, update_modified=False)
    return log


def send_batch(organization, period, rows, user=None):
    """Send the letters of the rows (the background job of a large month). Returns {sent, errors}."""
    sent, errors = 0, []
    for row in rows:
        log = send_one(organization, period, frappe._dict(row), user)
        if log.status == "error":
            errors.append({"employee": log.employee, "title": row.get("title"), "email": log.email, "error": log.error})
        else:
            sent += 1
    if frappe.flags.get("payslip_mailing_job"):
        frappe.publish_realtime("msgprint", _("Розрахункові листки: поставлено в чергу {0}, помилок {1}").format(
            sent, len(errors)), user=user)
    return {"sent": sent, "errors": errors}


def _job(organization, period, rows, user):
    frappe.flags.payslip_mailing_job = True
    try:
        send_batch(organization, period, rows, user)
    finally:
        frappe.flags.payslip_mailing_job = False


@frappe.whitelist()
def send_payslips(organization, period, employees=None):
    """«Надіслати розрахункові листки»: a letter with the own PDF to every employee of the month that has an e-mail
    (`employees` narrows them: the resending to one employee, the employees of one accrual). Returns what was queued,
    the errors and the employees without an e-mail."""
    _check_send(organization)
    period = _period(period)
    if period > _period(getdate()):
        frappe.throw(_("Місяць не може бути пізніше за поточний"))
    if not _outgoing_account():
        frappe.throw(_("Налаштуйте вихідну поштову скриньку сайту, щоб надсилати розрахункові листки"))
    targets = recipients(organization, period, _list(employees))
    without = [{"employee": r.employee, "title": r.title} for r in targets if not r.email]
    rows = [r for r in targets if r.email]
    user = frappe.session.user
    if len(rows) > BACKGROUND_FROM and not frappe.flags.in_test:
        frappe.enqueue(_job, queue="long", timeout=3600, organization=organization, period=period,
                       rows=[dict(r) for r in rows], user=user, enqueue_after_commit=True)
        return {"background": len(rows), "sent": 0, "errors": [], "without_email": without}
    return {"background": 0, **send_batch(organization, period, rows, user), "without_email": without}


@frappe.whitelist()
def send_for_accrual(name):
    """The command of a posted «Нарахування зарплати»: the payslips of its employees for its month."""
    doc = frappe.get_doc(ACCRUAL, name)
    doc.check_permission("read")
    if doc.docstatus != 1:
        frappe.throw(_("Розрахункові листки надсилаються після проведення нарахування"))
    employees = sorted({r.employee for r in (doc.get("employee_totals") or []) + (doc.get("accruals") or []) if r.employee})
    return send_payslips(doc.organization, doc.pay_period, employees)


def sync_statuses(organization, period):
    """Bring the queued rows of the journal in step with the mail queue: sent, or the error of the mail server."""
    rows = frappe.get_all(MAILING, filters={"organization": organization, "pay_period": _period(period),
                                            "status": "queued", "email_queue": ["is", "set"]},
                          fields=["name", "email_queue"], limit_page_length=0, ignore_permissions=True)
    if not rows:
        return
    queues = {q.name: q for q in frappe.get_all("Email Queue", filters={"name": ["in", [r.email_queue for r in rows]]},
                                                 fields=["name", "status", "error"], ignore_permissions=True)}
    for r in rows:
        q = queues.get(r.email_queue)
        status = QUEUE_STATUS.get(q.status) if q else None
        if status:
            values = {"status": status}
            if status == "error":
                values["error"] = (q.error or _("Поштовий сервер не прийняв лист"))[-1000:]
            frappe.db.set_value(MAILING, r.name, values, update_modified=False)


@frappe.whitelist()
def journal(organization, period):
    """The journal of the month for the accountant: every sending (to whom, when, by whom, the state, the error), the
    last one first, and the employees of the month without an e-mail."""
    frappe.has_permission(MAILING, "read", throw=True)
    period = _period(period)
    sync_statuses(organization, period)
    rows = frappe.get_all(MAILING, filters={"organization": organization, "pay_period": period},
                          fields=["name", "employee", "email", "sent_on", "sent_by", "status", "error"],
                          order_by="sent_on desc, creation desc", limit_page_length=0)
    titles = {}
    for r in rows:
        r.title = titles.setdefault(r.employee, frappe.db.get_value("Employee", r.employee, "title") or r.employee)
    without = [{"employee": r.employee, "title": r.title} for r in recipients(organization, period) if not r.email]
    return {"rows": rows, "without_email": without, "can_send": can_send()}
