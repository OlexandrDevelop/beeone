# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Currency Rate Import: parameters of the rates download from NBU (KOM-019); the algorithm is KOM-053."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, flt, getdate, now_datetime

from beeone_app.company.settings import ADMIN_ROLE

RUN_ROLES = (ADMIN_ROLE, "Бухгалтер")
RATE = "Currency Rate"
STATUS_CREATED, STATUS_UPDATED, STATUS_SKIPPED, STATUS_ERROR = "створено", "оновлено", "пропущено", "помилка"


def check_run_permission():
    """Only the administrator and the accountant start the download by hand."""
    if frappe.session.user == "Administrator" or set(RUN_ROLES) & set(frappe.get_roles()):
        return
    frappe.throw(_("Недостатньо прав для завантаження курсів валют"), frappe.PermissionError)


def _multiplicity(currency):
    """Multiplicity of the last register record of the currency, 1 when there is none."""
    value = frappe.db.get_value(
        RATE, {"currency": currency}, "multiplicity", order_by="rate_date desc, creation desc"
    )
    return int(value or 1)


def _write(currency, day, nbu_rate, overwrite_manual):
    """Create or overwrite one record; returns (status, message)."""
    name = frappe.db.get_value(RATE, {"currency": currency, "rate_date": day})
    multiplicity = _multiplicity(currency)
    values = {
        "rate": flt(nbu_rate) * multiplicity if multiplicity > 1 else flt(nbu_rate),
        "multiplicity": multiplicity,
        "source": "nbu",
        "loaded_at": now_datetime(),
    }
    if not name:
        frappe.get_doc({"doctype": RATE, "currency": currency, "rate_date": day, **values}).insert(
            ignore_permissions=True
        )
        return STATUS_CREATED, ""
    doc = frappe.get_doc(RATE, name)
    if doc.source != "nbu" and not overwrite_manual:
        return STATUS_SKIPPED, _("Курс введено вручну — не змінено")
    doc.update(values)
    doc.save(ignore_permissions=True)
    return STATUS_UPDATED, ""


def _journal(subject, content, status):
    frappe.get_doc({
        "doctype": "Activity Log",
        "subject": subject,
        "content": content,
        "status": status,
        "user": frappe.session.user,
        "reference_doctype": "Currency Rate Import",
        "communication_date": now_datetime(),
    }).insert(ignore_permissions=True)


def run_import(doc):
    """The algorithm of the download; returns {protocol, created, updated, skipped, errors}."""
    from beeone_app.company.doctype.currency_rate_import import currency_rate_import_checks as checks
    from beeone_app.company.doctype.currency_rate_import.nbu_client import NbuError, fetch_day

    checks.validate(doc)  # before any network request
    codes = [row.currency for row in doc.get("currencies") if row.currency]
    overwrite_manual = bool(doc.overwrite_manual)
    protocol = []
    _journal(
        _("Завантаження курсів валют НБУ: початок"),
        f"{getdate(doc.date_from)} — {getdate(doc.date_to)}; {', '.join(codes)}",
        "Success",
    )
    previous = frappe.flags.get("nbu_import")
    frappe.flags.nbu_import = True
    try:
        day, last = getdate(doc.date_from), getdate(doc.date_to)
        while day <= last:
            try:
                rows = {row.get("cc"): row for row in fetch_day(day)}
            except NbuError as exc:
                protocol += [
                    {"date": day, "currency": code, "status": STATUS_ERROR, "message": str(exc)}
                    for code in codes
                ]
                day = add_days(day, 1)
                continue
            for code in codes:
                row = rows.get(code)
                if row is None:
                    protocol.append({"date": day, "currency": code, "status": STATUS_ERROR,
                                     "message": _("НБУ не повернув курс")})
                    continue
                savepoint = "nbu_rate_write"
                frappe.db.savepoint(savepoint)
                try:
                    status, message = _write(code, day, row.get("rate"), overwrite_manual)
                except Exception as exc:
                    frappe.db.rollback(save_point=savepoint)
                    status, message = STATUS_ERROR, str(exc)
                protocol.append({"date": day, "currency": code, "status": status, "message": message})
            day = add_days(day, 1)
    finally:
        frappe.flags.nbu_import = previous

    count = lambda status: sum(1 for item in protocol if item["status"] == status)  # noqa: E731
    result = {
        "created": count(STATUS_CREATED),
        "updated": count(STATUS_UPDATED),
        "skipped": count(STATUS_SKIPPED),
        "errors": count(STATUS_ERROR),
        "protocol": protocol,
    }
    lines = [f"{item['date']} {item['currency']}: {item['status']} {item['message']}".rstrip()
             for item in protocol if item["status"] in (STATUS_SKIPPED, STATUS_ERROR)]
    _journal(
        _("Завантаження курсів валют НБУ: результат"),
        f"Створено: {result['created']}; оновлено: {result['updated']}; пропущено: {result['skipped']}; "
        f"помилок: {result['errors']}" + ("\n" + "\n".join(lines) if lines else ""),
        "Failed" if result["errors"] else "Success",
    )
    return result


class CurrencyRateImport(Document):
    @frappe.whitelist()
    def run(self):
        check_run_permission()
        return run_import(self)
