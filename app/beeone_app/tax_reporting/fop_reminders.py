"""Mail reminders of the sole proprietor: payments, reports, the income limit, the КЕП term (T-2888).

Daily (`run_daily`): for every organization on the single tax with the site option use_fop_mode the events of the day go
to the enabled users with the role «Адміністратор» or «Керівник»: an e-mail in the queue and a Notification Log. A
reminder is sent once: its key is a part of the Notification Log subject (as settlements/reminders.py).
`notify` is the one place that delivers an event; the same text also goes to Telegram (T-2899) right after the
Notification Log is created, for the Premium plan and a linked channel.
"""

import frappe
from frappe.utils import add_days, cint, flt, formatdate, get_url, getdate

ROLES = ("Адміністратор", "Керівник")
OFFSETS = (7, 2, 0)  # days before the deadline
LEVELS = (100, 95, 80)  # the shares of the limit, %; the highest crossed is sent
CERTIFICATE_DAYS = 30
SHORT = {"single_tax": "ЄП", "military_levy": "ВЗ", "ssc_self": "ЄСВ"}
MONTHS_GEN = ("січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня", "вересня", "жовтня",
              "листопада", "грудня")
DONE_STATUSES = ("sent", "accepted")
SUBJECT_LIMIT = 140


def _money(value):
    return f"{flt(value, 2):,.2f}".replace(",", " ").replace(".00", "").replace(".", ",")


def _date(day):
    day = getdate(day)
    return f"{day.day} {MONTHS_GEN[day.month - 1]}"


def organizations(today):
    """Organizations of the sole proprietors on the single tax (book «fop_single»); none without the site option."""
    from beeone_app.company.fop_mode import is_fop_mode
    from beeone_app.retail.tax_adapter import book_kind

    if not is_fop_mode():
        return []
    names = frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name", limit_page_length=0)
    return [name for name in names if book_kind(name, today) == "fop_single"]


def recipients():
    """{user: e-mail} of the enabled users with the role «Адміністратор» or «Керівник»."""
    users = frappe.get_all("Has Role", filters={"role": ["in", list(ROLES)], "parenttype": "User"}, pluck="parent",
                           limit_page_length=0)
    rows = frappe.get_all("User", filters={"name": ["in", list(set(users) - {"Administrator", "Guest"})], "enabled": 1},
                          fields=["name", "email"], limit_page_length=0)
    return {row.name: row.email for row in rows if row.email}


def _tag(key):
    return f"[{key}]"


def _already_sent(user, key):
    return bool(frappe.db.exists("Notification Log", {"for_user": user, "subject": ["like", f"%{_tag(key)}%"]}))


def notify(event):
    """Deliver the event {key, title, text, link} to the recipients not yet told; returns how many got it.

    The e-mail goes to the queue; a Notification Log with the key in the subject stays as the record. The same text
    goes to Telegram only when the Notification Log is new (no separate dedup); its failure stops nobody.
    """
    sent = 0
    telegram = _telegram_ready()
    for user, email in recipients().items():
        if _already_sent(user, event["key"]):
            continue
        subject = f"{event['title']} {_tag(event['key'])}"
        frappe.get_doc({
            "doctype": "Notification Log", "for_user": user, "type": "Alert", "email_sent": 1,
            "subject": subject[:SUBJECT_LIMIT], "email_content": frappe.utils.escape_html(event["text"]),
        }).insert(ignore_permissions=True)
        frappe.sendmail(recipients=[email], subject=event["title"], message=event["text"], delayed=True)
        if telegram:
            _telegram(user, event)
        sent += 1
    return sent


def _telegram_ready():
    from beeone_app.company import fop_mode, fop_telegram

    try:
        return bool(fop_mode.fop_premium() and fop_telegram.channel())
    except Exception:
        frappe.log_error(title="ФОП Telegram: нагадування")
        return False


def _telegram(user, event):
    from beeone_app.company import fop_telegram

    try:
        fop_telegram.send(user, event["text"], event.get("link"))
    except Exception:
        frappe.log_error(title="ФОП Telegram: нагадування")


def _link(path):
    return get_url(path)


def payment_events(org, today):
    from beeone_app.tax_reporting import fop_taxes

    events = []
    for year in {today.year, today.year - 1}:
        for row in fop_taxes.obligations(org, year, today):
            left = (getdate(row["deadline"]) - today).days
            if row["due"] <= 0 or left not in OFFSETS:
                continue
            url = _link("/app/fop-taxes")
            period = getdate(row["tax_period"]).isoformat()
            events.append({
                "key": f"fop-pay:{org}:{row['charge_kind']}:{period}:{left}",
                "title": f"Платіж {SHORT.get(row['charge_kind'], row['charge_kind'])}: строк {_date(row['deadline'])}",
                "text": f"До {_date(row['deadline'])} сплатити {SHORT.get(row['charge_kind'], row['charge_kind'])} "
                        f"{_money(row['due'])} грн. Квитанція: {url}",
                "link": url,
            })
    return events


def report_events(org, today):
    from beeone_app.tax_reporting.report.reporting_calendar import reporting_calendar

    rows = reporting_calendar.execute({
        "organizations": [org], "kind": "Reports", "date_from": today, "date_to": add_days(today, max(OFFSETS)),
        "pending_only": 1,
    })[1]
    events = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("deadline") or row.get("status") in DONE_STATUSES:
            continue
        left = (getdate(row["deadline"]) - today).days
        if left not in OFFSETS or not row.get("report_kind"):
            continue
        item = row.get("item") or row["report_kind"]
        events.append({
            "key": f"fop-report:{org}:{row['report_kind']}:{row.get('year')}/{row.get('period_number')}:"
                   f"{row.get('periodicity')}:{left}",
            "title": f"Звіт «{item}»: строк {_date(row['deadline'])}",
            "text": f"До {_date(row['deadline'])} подати звіт «{item}» за {row.get('period_label') or ''}. "
                    f"Звіти: {_link('/app/fop-reports')}",
            "link": _link("/app/fop-reports"),
        })
    return events


def _excess(income, cap):
    if income <= cap:
        return ""
    over = flt(income - cap, 2)
    return f" Перевищення {_money(over)} грн оподатковується за ставкою 15 % (п. 293.4 ПКУ)."


def limit_events(org, today):
    from beeone_app.finance.report.income_expense_cash_report import limits

    cap = limits.get_income_limit(org, today)
    if not cap:
        return []
    first = today.replace(month=1, day=1)
    rows = frappe.get_all("Tax Book Entry", filters={
        "organization": org, "entry_kind": "income", "entry_date": ["between", [first, today]],
    }, fields=["amount"], limit_page_length=0, ignore_permissions=True)
    income = flt(sum(flt(r.amount) for r in rows), 2)  # all the rates together from the beginning of the year
    share = flt(income / flt(cap) * 100, 1)
    level = next((value for value in LEVELS if share >= value), None)
    if not level:
        return []
    return [{
        "key": f"fop-limit:{org}:{today.year}:{level}",
        "title": f"Ліміт доходу: {level} %",
        "text": f"Дохід за {today.year} рік досяг {level} % ліміту єдиного податку ({_money(cap)} грн), "
                f"зараз {share:g} %.{_excess(income, cap)} Доходи: {_link('/app/fop-income')}",
        "link": _link("/app/fop-income"),
    }]


def certificate_events(org, today):
    events = []
    for setting in frappe.get_all("Reporting Setting", filters={"organization": org, "disabled": 0},
                                  fields=["name", "certificate_valid_to"], limit_page_length=0):
        if not setting.certificate_valid_to:
            continue
        valid_to = getdate(setting.certificate_valid_to)
        if add_days(valid_to, -CERTIFICATE_DAYS) != today:
            continue
        events.append({
            "key": f"fop-cert:{org}:{setting.name}:{valid_to.isoformat()}",
            "title": f"Сертифікат КЕП діє до {formatdate(valid_to)}",
            "text": f"Сертифікат КЕП діє до {formatdate(valid_to)}: лишилось {CERTIFICATE_DAYS} днів. "
                    "Оновіть сертифікат, щоб звіти подавалися без перерви.",
        })
    return events


def run_daily(today=None) -> int:
    """Send the reminders of the day; returns how many messages were created."""
    today = getdate(today or frappe.utils.today())
    sent = 0
    for org in organizations(today):
        for make in (payment_events, report_events, limit_events, certificate_events):
            for event in make(org, today):
                sent += notify(event)
    return sent
