# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Звіти ФОП: декларація єдиного податку в 3 кроки (docs/фоп/режим-фоп.md §6.6, макет 6-zvity.png, T-2896).

Список звітів року — Reporting Calendar (kind Reports). `prepare` забезпечує ЄСВ (SSC Self Calculation за квартал для
3 групи, за всі квартали року для 1–2 груп) і заповнює Regulated Report `ep_fop` (`fill.fill_all`). Крок 2 зберігає ключ
КЕП у Reporting Setting (`key_data` / `key_password` — зашифровані) і перевіряє його `e_filing.verify_key`; крок 3 проводить
звіт і підписує-надсилає `e_filing.sign_and_send`. Квитанції — `e_filing.refresh_receipts` і щогодинний `refresh_pending`.
Щодня `notify_accepted` пише один лист «Декларацію прийнято» на кожен прийнятий звіт (через `fop_reminders.notify`).
"""

import base64
import binascii

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, nowdate

KIND = "ep_fop"
ROLES = {"Бухгалтер-обліковець", "Головний бухгалтер", "Керівник", "Адміністратор", "System Manager"}
SPAN = {"month": 1, "quarter": 3, "half_year": 6, "nine_months": 9, "year": 12}
EARLY, READY, SIGNED, SENT, ACCEPTED, REJECTED = "early", "ready", "signed", "sent", "accepted", "rejected"
LABELS = {
    EARLY: "Ще рано", READY: "Готова до перевірки", SIGNED: "Підписана", SENT: "Надіслана",
    ACCEPTED: "Прийнята", REJECTED: "Відхилена",
}
NO_KEY = "Завантажте файл ключа КЕП і введіть пароль"
BAD_KEY = "Не вдалося відкрити ключ. Перевірте файл ключа і пароль та спробуйте ще раз"
NOTIFY_DAYS = 7  # a report accepted earlier is not announced (the key of the letter keeps it once anyway)


def check_access(user=None):
    user = user or frappe.session.user
    if user != "Administrator" and not ROLES.intersection(frappe.get_roles(user)):
        frappe.throw(_("Недостатньо прав для звітів ФОП"), frappe.PermissionError)


def organization_of(organization=None):
    from beeone_app.company.fop_mode import _organization

    org = _organization(organization)
    if not org:
        frappe.throw(_("Вкажіть організацію"))
    return org


# ---------------------------------------------------------------- the list of the reports


def period_end(year, periodicity, number):
    import calendar
    from datetime import date

    span = SPAN.get(periodicity, 12)
    month = span if span >= 6 else cint(number or 1) * span
    return date(cint(year), month, calendar.monthrange(cint(year), month)[1])


def state_of(status, end, today=None):
    """The state the sole proprietor sees for the status of a report and the end of its period."""
    today = getdate(today or nowdate())
    if status == "accepted":
        return ACCEPTED
    if status == "rejected":
        return REJECTED
    if status == "sent":
        return SENT
    if status == "signed":
        return SIGNED
    return READY if today > getdate(end) else EARLY


def _reason(report):
    return frappe.db.get_value("Signed Document", {"source_doctype": "Regulated Report", "source_document": report,
                                                   "status": "rejected"}, "comment", order_by="creation desc")


def reports(organization, year, today=None) -> list[dict]:
    """The reports of the year by the calendar (the deadlines of the year and of the next one), with the state."""
    from beeone_app.tax_reporting.report.reporting_calendar import reporting_calendar

    org, year, today = organization_of(organization), cint(year), getdate(today or nowdate())
    out = []
    for deadline_year in (year, year + 1):
        rows = reporting_calendar.execute({
            "organizations": [org], "kind": "Reports", "pending_only": 0,
            "date_from": f"{deadline_year}-01-01", "date_to": f"{deadline_year}-12-31",
        })[1]
        for row in rows:
            if not isinstance(row, dict) or not row.get("report_kind") or cint(row.get("year")) != year:
                continue
            end = period_end(year, row.get("periodicity"), row.get("period_number"))
            state = state_of(row.get("status"), end, today)
            reason = _reason(row.get("report")) if state == REJECTED and row.get("report") else None
            label = LABELS[state] + (f" ({reason})" if reason else "")
            if state == ACCEPTED and row.get("report"):
                number = frappe.db.get_value("Regulated Report", row.get("report"), "dps_reg_number")
                label += f" (№ {number})" if number else ""
            out.append({
                "report": row.get("report"), "report_kind": row["report_kind"], "item": row.get("item"),
                "year": year, "periodicity": row.get("periodicity"), "period_number": cint(row.get("period_number")),
                "period_label": row.get("period_label"), "deadline": str(row["deadline"]), "status": row.get("status"),
                "state": state, "state_label": label, "reason": reason,
                "wizard": int(frappe.db.get_value("Report Kind", row["report_kind"], "code") == KIND),
            })
    return sorted(out, key=lambda r: (r["deadline"], r["item"] or ""))


# ---------------------------------------------------------------- filed outside BeeOne


def mark_filed(organization, year, period, reg_number=None) -> dict:
    """«Вже подано»: the declaration was filed before BeeOne (in the cabinet, M.E.Doc, Taxer…): accepted, with the
    registration number of the receipt when it is known; nothing is sent."""
    check_access()
    name = prepare(organization, year, period)
    doc = frappe.get_doc("Regulated Report", name)
    doc.db_set({"status": "accepted", "dps_reg_number": (reg_number or "").strip() or None})
    doc.add_comment("Comment", _("Позначено поданою поза BeeOne"))
    return {"report": name, "status": "accepted"}


# ---------------------------------------------------------------- prepare


def _group(org, year, period):
    from beeone_app.company.policy import policy_on_date

    end = period_end(year, "quarter", period)
    policy = policy_on_date(org, end)
    return {"simplified_1": 1, "simplified_2": 2, "simplified_3": 3}.get(policy.tax_system) if policy else None


def _ensure_ssc(org, year, quarters):
    from beeone_app.company.policy import policy_on_date
    from beeone_app.tax_reporting.doctype.ssc_self_calculation.ssc_self_calculation import create_for_quarter

    for quarter in quarters:
        policy = policy_on_date(org, period_end(year, "quarter", quarter))
        if policy and policy.ssc_self_payer:
            create_for_quarter(org, year, quarter)


def find_report(org, year, periodicity, number, kind):
    return frappe.db.get_value("Regulated Report", {
        "organization": org, "report_kind": kind, "year": year, "period_number": number, "periodicity": periodicity,
        "docstatus": ["<", 2], "status": ["!=", "outdated"],
    }, "name", order_by="creation desc")


@frappe.whitelist()
def prepare(organization, year, period) -> str:
    """The declaration `ep_fop` of the period ready for the check: the ESV is ensured, the report is found or created
    and filled. The 3rd group files by the quarter `period`, the groups 1–2 — the year (`period` is its quarter).
    Idempotent; a report already signed or sent is returned as it is. Returns the name of the report."""
    check_access()
    org, year, period = organization_of(organization), cint(year), cint(period)
    if period not in (1, 2, 3, 4):
        frappe.throw(_("Квартал має бути від 1 до 4"))
    group = _group(org, year, period)
    if not group:
        frappe.throw(_("За цей період ФОП не на єдиному податку"))
    quarterly = group == 3
    _ensure_ssc(org, year, [period] if quarterly else [1, 2, 3, 4])
    kind = frappe.db.get_value("Report Kind", {"code": KIND})
    if not kind:
        frappe.throw(_("Немає виду звіту «Декларація платника єдиного податку — ФОП»"))
    periodicity, number = ("quarter", period) if quarterly else ("year", 1)
    name = find_report(org, year, periodicity, number, kind)
    if name:
        doc = frappe.get_doc("Regulated Report", name)
    else:
        doc = frappe.get_doc({
            "doctype": "Regulated Report", "organization": org, "report_kind": kind, "periodicity": periodicity,
            "year": year, "period_number": number, "report_type": "original", "posting_date": getdate(),
        }).insert()
    if doc.docstatus == 0 and doc.status not in ("signed", "sent", "accepted"):
        doc.fill_all()
    return doc.name


# ---------------------------------------------------------------- step 1: the numbers


def _line(rows, code):
    return flt(rows.get(code))


def numbers(report) -> dict:
    """«Перевірте цифри»: the income of the book, the single tax, the military levy and the appendix of the ESV, each with
    the way it is counted (the amounts are the ones of the declaration that goes to ДПС)."""
    from beeone_app.tax_reporting.xml_forms import ep_fop

    doc = frappe.get_doc("Regulated Report", report)
    doc.check_permission("read")
    groups = ep_fop.groups_of(doc)
    group = max(groups) if groups else None
    rows = groups.get(group) or {}
    quarterly = group == 3
    levy = ep_fop.military_levy(doc, groups)
    months = ep_fop.ssc_months(doc, quarterly)
    ssc_total = flt(sum(m[2] for m in months.values()), 2)
    money = lambda v: f"{flt(v, 2):,.2f}".replace(",", " ").replace(".", ",")  # noqa: E731
    if quarterly:
        income, tax = _line(rows, "6"), _line(rows, "8")
        tax_how = f"дохід кварталу {money(income)} грн × {flt(rows.get('7')):g} % = {money(tax)} грн (п. 293.3, п. 295.3 ПКУ)"
        levy_amount = flt(levy.get("R025G3"))
        levy_how = f"дохід з початку року {money(rows.get('4'))} грн × 1 % мінус обчислене раніше = {money(levy_amount)} грн"
    else:
        income, tax = _line(rows, "4"), _line(rows, "11")
        tax_how = f"фіксована ставка ЄП за {int(_line(rows, '2'))} міс. = {money(tax)} грн (п. 293.2, п. 295.1 ПКУ)"
        levy_amount = flt(levy.get("R022G3"))
        levy_how = f"10 % мінімальної зарплати за кожен місяць року = {money(levy_amount)} грн"
    ssc_how = (f"додаток 1: внесок ЄСВ за {len(months)} міс. = {money(ssc_total)} грн (22 % від бази кожного місяця)"
               if months else "додаток ЄСВ не додається: немає проведеного розрахунку ЄСВ за період")
    return {
        "report": doc.name, "group": group, "period_label": f"{doc.period_from} — {doc.period_to}",
        "filing_deadline": str(doc.filing_deadline or ""), "payment_deadline": str(doc.payment_deadline or ""),
        "income": flt(income, 2), "single_tax": flt(tax, 2), "military_levy": flt(levy_amount, 2),
        "esv": ssc_total, "esv_months": len(months), "amount_to_pay": flt(doc.amount_to_pay, 2),
        "lines": [
            {"title": _("Дохід з книги обліку"), "amount": flt(income, 2),
             "how": _("усі надходження, визнані доходом, за період")},
            {"title": _("Єдиний податок"), "amount": flt(tax, 2), "how": tax_how},
            {"title": _("Військовий збір"), "amount": flt(levy_amount, 2), "how": levy_how},
            {"title": _("Додаток ЄСВ"), "amount": ssc_total, "how": ssc_how},
        ],
        "checks": [{"code": c.check_code, "text": c.message or c.check_text, "result": c.result}
                   for c in doc.get("checks") or [] if c.result != "Пройдено"],
        "status": doc.status,
    }


# ---------------------------------------------------------------- step 2: the key


def _setting(organization, office=None):
    """The Reporting Setting of the organization; with the tax office (code, name) a missing one is created."""
    name = frappe.db.get_value("Reporting Setting", {"organization": organization, "disabled": 0})
    if name:
        return frappe.get_doc("Reporting Setting", name)
    if not office:
        return None
    from beeone_app.tax_reporting import e_filing

    doc = frappe.get_doc({"doctype": "Reporting Setting", "organization": organization, "provider": e_filing.PROVIDER,
                          "tax_office_code": office[0], "tax_office_name": office[1], "sign_level": "cades_t", "ca_mode": "online",
                          "dps_environment": "production"})
    doc.flags.ignore_permissions = True
    return doc.insert()


def key_status(organization=None) -> dict:
    """What step 2 shows: no key → asks to load it; a key checked by `verify_key` → the holder and the term."""
    org = organization_of(organization)
    setting = _setting(org)
    if not setting or not (setting.get("key_file") or setting.get("key_data")):
        return {"has_key": 0, "verified": 0, "needs_office_code": int(not setting), "message": _(NO_KEY)}
    valid_to = setting.get("certificate_valid_to")
    verified = bool(setting.get("last_key_check")) and (not valid_to or getdate(valid_to) >= getdate())
    return {"has_key": 1, "verified": int(verified), "holder": setting.get("certificate_holder"),
            "valid_to": str(valid_to or ""), "file_name": setting.get("key_file_name"),
            "message": "" if verified else _("Ключ збережено, але ще не перевірено або сертифікат закінчився")}


def _attach(setting, file_name, data):
    """The key as a private file of the setting: the signing service reads the key of a setting from `key_file`."""
    file = frappe.get_doc({
        "doctype": "File", "file_name": file_name, "content": data, "is_private": 1,
        "attached_to_doctype": "Reporting Setting", "attached_to_name": setting.name,
        "attached_to_field": "key_file",
    })
    file.flags.ignore_permissions = True
    file.insert()
    return file.file_url


@frappe.whitelist()
def save_key(organization, file_name, content, password, tax_office_code=None, tax_office_name=None) -> dict:
    """Step 2: the key file (base64) and its password go to the Reporting Setting (encrypted) and the key is checked.
    A first key of an organization also needs its tax office: the code (4 digits) and the name (both go to the XML). Returns {ok, message}; the message
    never holds the password."""
    from beeone_app.tax_reporting import e_filing
    from beeone_app.tax_reporting.integrations.sign_service import SignatureError

    check_access()
    org = organization_of(organization)
    if not content or not password:
        return {"ok": False, "message": _(NO_KEY)}
    try:
        data = base64.b64decode(content, validate=True)
    except (binascii.Error, ValueError):
        return {"ok": False, "message": _("Файл ключа не прочитано: завантажте його ще раз")}
    office = ((tax_office_code or "").strip(), (tax_office_name or "").strip())
    if not _setting(org) and not all(office):
        return {"ok": False, "needs_office_code": 1,
                "message": _("Вкажіть код (4 цифри) і назву вашої податкової інспекції")}
    setting = _setting(org, office)
    setting.flags.ignore_permissions = True
    setting.provider = e_filing.PROVIDER
    setting.key_file_name = (file_name or "Key-6.dat")[:250]
    setting.key_data = content
    setting.key_password = password
    setting.key_file = _attach(setting, setting.key_file_name, data)
    setting.save()
    frappe.db.commit()
    try:
        info = e_filing.verify_key(setting.name)
    except SignatureError:
        return {"ok": False, "message": _(BAD_KEY)}
    except frappe.ValidationError as exc:
        return {"ok": False, "message": str(exc).replace(password, "***")}
    return {"ok": True, "message": _("Ключ перевірено"), "holder": info.get("certificate_holder"),
            "valid_to": info.get("certificate_valid_to")}


# ---------------------------------------------------------------- step 3: send


@frappe.whitelist()
def send(report) -> dict:
    """Step 3: the report is posted and signed and sent by the key of the setting; returns the status."""
    from beeone_app.tax_reporting import e_filing

    check_access()
    doc = frappe.get_doc("Regulated Report", report)
    doc.check_permission("submit")
    status = key_status(doc.organization)
    if not status["has_key"]:
        frappe.throw(_(NO_KEY), title=_("Подання в ДПС"))
    errors = [c for c in doc.get("checks") or [] if c.result == "Помилка"]
    if errors:
        frappe.throw(_("Звіт має помилки перевірки: виправте їх перед поданням ({0})").format(
            "; ".join(f"{c.check_code}: {c.message or c.check_text}" for c in errors[:5])))
    if doc.docstatus == 0:
        doc.submit()
    result = e_filing.sign_and_send("Regulated Report", doc.name)
    status = frappe.db.get_value("Regulated Report", doc.name, "status")
    return {"report": doc.name, "journal": result.get("journal"), "status": status,
            "state": state_of(status, doc.period_to)}


@frappe.whitelist()
def refresh(report) -> dict:
    """«Оновити квитанції» of the report: the receipts of its last sent journal entry."""
    from beeone_app.tax_reporting import e_filing

    check_access()
    doc = frappe.get_doc("Regulated Report", report)
    doc.check_permission("read")
    journal = frappe.db.get_value("Signed Document", {"source_doctype": "Regulated Report", "source_document": report},
                                  "name", order_by="creation desc")
    if journal:
        e_filing.refresh_receipts(journal)
    status = frappe.db.get_value("Regulated Report", report, "status")
    return {"report": report, "status": status, "state": state_of(status, doc.period_to),
            "reason": _reason(report) if status == "rejected" else None}


# ---------------------------------------------------------------- the letter «Декларацію прийнято»


def notify_accepted(today=None) -> int:
    """Daily: one letter «Декларацію прийнято» for every declaration that became accepted; returns how many were sent.
    The key of the event holds the report, so a day later or a second run sends nothing again."""
    from beeone_app.tax_reporting import fop_reminders

    today = getdate(today or nowdate())
    kind = frappe.db.get_value("Report Kind", {"code": KIND})
    if not kind:
        return 0
    sent = 0
    for org in fop_reminders.organizations(today):
        # the journal entry becomes «accepted» with the final receipt (db_set moves its modified date)
        names = frappe.get_all("Signed Document", filters={
            "organization": org, "source_doctype": "Regulated Report", "status": "accepted", "report_kind": kind,
            "modified": [">=", add_days(today, -NOTIFY_DAYS)],
        }, pluck="source_document", limit_page_length=0, ignore_permissions=True)
        for name in dict.fromkeys(names):
            row = frappe.db.get_value("Regulated Report", name, ["year", "periodicity", "period_number", "dps_reg_number"],
                                      as_dict=True)
            if not row:
                continue
            period = f"{row.period_number} кв. {row.year}" if row.periodicity == "quarter" else f"{row.year} рік"
            number = f" Реєстраційний номер: {row.dps_reg_number}." if row.dps_reg_number else ""
            sent += fop_reminders.notify({
                "key": f"fop-accepted:{name}", "title": "Декларацію прийнято",
                "text": f"Декларацію платника єдиного податку за {period} прийнято ДПС.{number} "
                        f"Звіти: {fop_reminders._link('/app/fop-reports')}",
            })
    return sent
