# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

import json
from typing import Any

import frappe
from frappe import _
from frappe.utils import getdate, now_datetime

ALLOWED_ROLES = {
    "Administrator",
    "System Manager",
    "Адміністратор",
    "Групове перепроведення",
}

EXCLUDED_DOCTYPES = {"Month Closing"}
SCOPES = ("posted", "all")
ON_ERRORS = ("stop", "continue")
LOCK_KEY = "group-repost"
PROGRESS_KEY = "group-repost-progress"
BACKGROUND_THRESHOLD = 200


def _check_permission() -> None:
    user = frappe.session.user
    if user == "Administrator":
        return
    if not set(frappe.get_roles(user)).intersection(ALLOWED_ROLES):
        frappe.throw(_("Немає прав на групове перепроведення"), exc=frappe.PermissionError)


def _parse(value: Any, default: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except Exception:
            return default
    return default if value is None else value


def _threshold() -> int:
    # the setting is optional: without the field the default applies (no message for the user)
    if not frappe.get_meta("System Settings").has_field("background_threshold"):
        return BACKGROUND_THRESHOLD
    value = frappe.db.get_single_value("System Settings", "background_threshold")
    return int(value) if value else BACKGROUND_THRESHOLD


@frappe.whitelist()
def get_postable_doctypes() -> list[str]:
    """Submittable documents with register movements, except Month Closing."""
    _check_permission()
    from frappe.beeone.registers import meta as reg_meta

    result = []
    for dt in frappe.get_all("DocType", filters={"is_submittable": 1, "istable": 0}, pluck="name"):
        if dt in EXCLUDED_DOCTYPES or not reg_meta.movement_registers(dt):
            continue
        if frappe.has_permission(dt, "submit"):
            result.append(dt)
    return sorted(result)


def _validate(period_from, period_to, organization, document_types, scope, on_error) -> list[str]:
    if not period_from:
        frappe.throw(_("Не вказано початок періоду"))
    if not period_to:
        frappe.throw(_("Не вказано кінець періоду"))
    if getdate(period_from) > getdate(period_to):
        frappe.throw(_("Початок періоду пізніший за кінець"))
    if scope not in SCOPES:
        frappe.throw(_("Недопустиме значення параметра «Що перепроводити»"))
    if on_error not in ON_ERRORS:
        frappe.throw(_("Недопустиме значення параметра «При помилці»"))

    types = [r.get("document_type") if isinstance(r, dict) else r for r in document_types or []]
    types = [t for t in types if t]
    if not types:
        frappe.throw(_("Не вибрано жодного виду документів"))
    for dt in types:
        if dt in EXCLUDED_DOCTYPES or not frappe.db.exists("DocType", dt):
            frappe.throw(_("Вид документа «{0}» не проводиться").format(dt))
        if not frappe.get_meta(dt).is_submittable:
            frappe.throw(_("Вид документа «{0}» не проводиться").format(dt))
        if not frappe.has_permission(dt, "submit"):
            frappe.throw(_("Немає права проведення документів виду «{0}»").format(dt))
    if organization and not frappe.has_permission("Organization", "read", organization):
        frappe.throw(_("Немає доступу до організації «{0}»").format(organization))
    return types


def _select_documents(types, period_from, period_to, organization, scope) -> list[dict[str, Any]]:
    """Documents ordered ascending by (date, time, name) across all types."""
    docstatus = [1] if scope == "posted" else [0, 1]
    start = f"{getdate(period_from)} 00:00:00"
    end = f"{getdate(period_to)} 23:59:59"
    rows: list[dict[str, Any]] = []
    for dt in types:
        meta = frappe.get_meta(dt)
        filters: dict[str, Any] = {"docstatus": ["in", docstatus]}
        if meta.has_field("deletion_mark"):
            filters["deletion_mark"] = 0
        if organization and meta.has_field("organization"):
            filters["organization"] = organization
        date_field = "posting_date" if meta.has_field("posting_date") else "creation"
        time_field = "posting_time" if meta.has_field("posting_time") else None
        # the period is a condition of the query, not a filter over every document of the kind
        if date_field == "posting_date":
            filters["posting_date"] = ["between", [getdate(period_from), getdate(period_to)]]
        else:
            filters["creation"] = ["between", [start, end]]
        fields = ["name", "docstatus", date_field]
        if time_field:
            fields.append(time_field)
        for rec in frappe.get_list(dt, filters=filters, fields=fields, limit_page_length=0):
            moment = f"{rec.get(date_field)} {rec.get(time_field) or '00:00:00'}"
            if date_field == "posting_date" and not (start <= f"{rec.get(date_field)} 00:00:00" <= end):
                continue
            if date_field == "creation" and not (start <= str(rec.get(date_field)) <= end):
                continue
            rows.append({"doctype": dt, "name": rec.name, "docstatus": rec.docstatus, "moment": moment})
    rows.sort(key=lambda r: (r["moment"], r["doctype"], r["name"]))
    return rows


@frappe.whitelist()
def count_documents(
    period_from=None, period_to=None, organization=None, document_types=None, scope="posted"
) -> dict[str, Any]:
    _check_permission()
    types = _validate(period_from, period_to, organization, _parse(document_types, []), scope, "continue")
    total = len(_select_documents(types, period_from, period_to, organization, scope))
    return {"count": total, "background": total > _threshold()}


def _progress(user, **values) -> None:
    """The state of the running reposting for the page's progress bar (read by get_progress)."""
    state = frappe.cache.get_value(PROGRESS_KEY) or {}
    state.update(values, user=user)
    frappe.cache.set_value(PROGRESS_KEY, state, expires_in_sec=6 * 3600)


@frappe.whitelist()
def get_progress() -> dict[str, Any]:
    """Progress of the running (or the last) reposting: total, processed, posted, failed, current, done, result."""
    _check_permission()
    return frappe.cache.get_value(PROGRESS_KEY) or {}


def _run(rows, restore_sequences, on_error, user) -> dict[str, Any]:
    from beeone_app.administration.audit import log_event

    processed = posted = 0
    errors: list[dict[str, str]] = []
    started = now_datetime()
    log_event(
        _("Групове перепроведення: початок"),
        _("Документів до перепроведення: {0}; при помилці: {1}").format(len(rows), on_error),
    )
    _progress(user, total=len(rows), processed=0, posted=0, failed=0, current=None, done=False,
              result=None, started=str(started))
    for row in rows:
        processed += 1
        if processed == 1 or processed % 5 == 0 or processed == len(rows):
            _progress(user, processed=processed - 1, posted=posted, failed=len(errors),
                      current={"doctype": row["doctype"], "name": row["name"]})
        savepoint = f"repost_{processed}"
        frappe.db.savepoint(savepoint)
        try:
            doc = frappe.get_doc(row["doctype"], row["name"])
            if doc.docstatus == 1:
                doc.repost()
            else:
                doc.submit()
            posted += 1
        except Exception as exc:
            frappe.db.rollback(save_point=savepoint)
            errors.append({"document_type": row["doctype"], "document": row["name"], "message": str(exc)})
            if on_error == "stop":
                break
    result = {
        "processed": processed,
        "posted": posted,
        "failed": len(errors),
        "errors": errors,
        "seconds": (now_datetime() - started).total_seconds(),
        "restore_sequences": bool(restore_sequences),
    }
    _progress(user, processed=processed, posted=posted, failed=len(errors), current=None, done=True, result=result)
    log_event(
        _("Групове перепроведення: результат"),
        _("Оброблено {0}, проведено {1}, помилок {2}").format(processed, posted, len(errors))
        + "".join(f"\n{e['document_type']} {e['document']}: {e['message']}" for e in errors[:50]),
        status="Failed" if errors else "Success",
    )
    return result


def _run_in_background(rows, restore_sequences, on_error, user) -> None:
    frappe.set_user(user)
    try:
        result = _run(rows, restore_sequences, on_error, user)
        frappe.publish_realtime("batch_reposting_done", result, user=user)
    finally:
        frappe.cache.delete_value(LOCK_KEY)


@frappe.whitelist()
def run_reposting(
    period_from=None,
    period_to=None,
    organization=None,
    document_types=None,
    scope="posted",
    restore_sequences=1,
    on_error="continue",
    background=None,
) -> dict[str, Any]:
    _check_permission()
    types = _validate(period_from, period_to, organization, _parse(document_types, []), scope, on_error)

    holder = frappe.cache.get_value(LOCK_KEY)
    if holder:
        frappe.throw(_("Групове перепроведення уже виконується (користувач {0})").format(holder))

    rows = _select_documents(types, period_from, period_to, organization, scope)
    use_background = bool(int(background)) if background is not None else len(rows) > _threshold()

    frappe.cache.set_value(LOCK_KEY, frappe.session.user)
    if use_background:
        frappe.enqueue(
            "beeone_app.administration.page.batch_reposting.batch_reposting._run_in_background",
            queue="long",
            rows=rows,
            restore_sequences=restore_sequences,
            on_error=on_error,
            user=frappe.session.user,
        )
        return {"queued": True, "total": len(rows)}
    try:
        return _run(rows, restore_sequences, on_error, frappe.session.user)
    finally:
        frappe.cache.delete_value(LOCK_KEY)
