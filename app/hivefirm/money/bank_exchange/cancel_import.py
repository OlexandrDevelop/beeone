# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Cancel of a statement import, command «Скасувати завантаження» (GRO-289).
Source of truth: docs/гроші/обмін-з-банком.md, "Поведінка при помилці"; docs/гроші/рядок-банківської-виписки.md,
"Перевірки при записі".

`cancel_import(names, exchange_log, bank_account, period)`: the lines are chosen by names, by a run (`exchange_log`) or by
the account and the period of `operation_date`. A line without a document is deleted with the flag `bank_import`. A line
with a document: the document is deleted only when nothing depends on it (a posted one is cancelled first) and its day is
not in a closed period; otherwise the line stays and the reason goes to `errors`. Every line is a savepoint of its own.
The summary `{deleted_lines, deleted_documents, errors}` is written to `Exchange Log` with the note «Скасування завантаження».
"""

import json

import frappe
from frappe.utils import getdate

LINE = "Bank Statement Line"
NOTE = "Скасування завантаження"
ROLES = ("Бухгалтер-обліковець", "Керівник", "Адміністратор")
DOCUMENT_TYPES = ("Bank Receipt", "Bank Payment")
PERIOD_MESSAGE = "Заборонено в закритому періоді"
DEPENDENTS_MESSAGE = "Є підлеглі документи"


@frappe.whitelist()
def cancel_import(names=None, exchange_log=None, bank_account=None, period=None):
    """Returns {"deleted_lines": n, "deleted_documents": n, "errors": [{"line", "message"}]}."""
    _check_permission()
    names = _as_list(names)
    period = _as_period(period)
    if not (names or exchange_log or bank_account):
        frappe.throw("Вкажіть рядки, запуск або рахунок і період для скасування завантаження")
    if period and not bank_account:
        frappe.throw("Період вказується разом з рахунком")

    result = {"deleted_lines": 0, "deleted_documents": 0, "errors": []}
    previous = frappe.flags.get("bank_import")
    frappe.flags.bank_import = True
    try:
        for name in _select(names, exchange_log, bank_account, period):
            _cancel_line(name, result)
    finally:
        frappe.flags.bank_import = previous
    result["log"] = _write_log(result, exchange_log)
    return result


def _check_permission():
    user = frappe.session.user
    if user == "Administrator" or set(ROLES) & set(frappe.get_roles(user)):
        return
    frappe.throw("Немає права скасовувати завантаження виписки", frappe.PermissionError)


def _as_list(value):
    if isinstance(value, str):
        value = json.loads(value) if value.strip().startswith("[") else [v.strip() for v in value.split(",") if v.strip()]
    return list(value or [])


def _as_period(value):
    """(from, to) of dates from a list, a dict or their JSON; None when not given."""
    if isinstance(value, str) and value.strip():
        value = json.loads(value)
    if not value:
        return None
    if isinstance(value, dict):
        value = (value.get("from") or value.get("from_date"), value.get("to") or value.get("to_date"))
    start, end = value
    return (getdate(start) if start else None, getdate(end) if end else None)


def _select(names, exchange_log, bank_account, period):
    filters = {}
    if names:
        filters["name"] = ["in", names]
    if bank_account:
        filters["bank_account"] = bank_account
    if period:
        start, end = period
        if start and end:
            filters["operation_date"] = ["between", [start, end]]
        elif start:
            filters["operation_date"] = [">=", start]
        elif end:
            filters["operation_date"] = ["<=", end]
    if exchange_log:
        run_filters = _run_filters(exchange_log)
        if "bank_account" in filters and run_filters["bank_account"] != filters["bank_account"]:
            return []
        filters.update(run_filters)
    return frappe.get_all(LINE, filters=filters, pluck="name", order_by="operation_date desc, name desc")


def _run_filters(exchange_log):
    """The lines of a run: its account, created from the creation of the run until its journal row was written."""
    log = frappe.db.get_value("Exchange Log", exchange_log, ["reference", "started"], as_dict=True)
    if not log:
        frappe.throw(f"Запис журналу обміну {exchange_log} не знайдено", frappe.DoesNotExistError)
    run = frappe.db.get_value("Bank Exchange Run", log.reference, ["bank_account", "creation"], as_dict=True)
    if not run:
        frappe.throw(f"Запис журналу {exchange_log} не належить запуску обміну з банком")
    return {"bank_account": run.bank_account, "creation": ["between", [run.creation, log.started]]}


# --- one line --------------------------------------------------------------------------------------------------------


def _cancel_line(name, result):
    point = "bank_cancel_line"
    frappe.db.savepoint(point)
    try:
        values = frappe.db.get_value(LINE, name, ["document_type", "document"], as_dict=True)
        has_document = bool(values and values.document)
        if has_document:
            _delete_document(name, values.document_type, values.document)
        frappe.delete_doc(LINE, name, ignore_permissions=True, force=True)
    except Exception as e:
        frappe.db.rollback(save_point=point)
        result["errors"].append({"line": name, "message": _message(e)})
        return
    result["deleted_lines"] += 1
    result["deleted_documents"] += has_document


def _delete_document(line_name, doctype, name):
    """Cancels (when posted) and deletes the document of the line; refuses on dependents and a closed period."""
    from frappe.beeone.registers.posting import period_locked
    from frappe.model.delete_doc import check_if_doc_is_dynamically_linked, check_if_doc_is_linked

    if doctype not in DOCUMENT_TYPES or not frappe.db.exists(doctype, name):
        return  # the document is already gone: only the line is left
    doc = frappe.get_doc(doctype, name)
    if period_locked(doc):
        frappe.throw(PERIOD_MESSAGE)

    # the line itself and its mirror link must not count as dependents
    frappe.db.set_value(LINE, line_name, {"document_type": None, "document": None}, update_modified=False)
    try:
        check_if_doc_is_linked(doc, method="Delete")
        check_if_doc_is_dynamically_linked(doc, method="Delete")
    except frappe.LinkExistsError:
        frappe.throw(DEPENDENTS_MESSAGE)
    if doc.docstatus == 1:
        doc.flags.ignore_permissions = True
        doc.cancel()
        doc = frappe.get_doc(doctype, name)
    if doc.get("statement_line"):
        frappe.db.set_value(doctype, name, "statement_line", None, update_modified=False)
    frappe.delete_doc(doctype, name, ignore_permissions=True, force=True)


def _message(exc):
    return str(exc) or exc.__class__.__name__


# --- the journal -----------------------------------------------------------------------------------------------------


def _write_log(result, exchange_log):
    from frappe.beeone.exchange import FAILED, IMPORT, PARTIAL, SUCCESS, journal

    errors = len(result["errors"])
    if not errors:
        status = SUCCESS
    else:
        status = PARTIAL if result["deleted_lines"] else FAILED
    summary = {k: result[k] for k in ("deleted_lines", "deleted_documents")}
    summary["errors"] = result["errors"]
    return journal(
        "bank_exchange",
        IMPORT,
        status,
        reference=exchange_log,
        created=0,
        errors=errors,
        details={
            "note": NOTE,
            "summary": f"{NOTE}: видалено рядків {result['deleted_lines']}, документів {result['deleted_documents']}, помилок {errors}",
            **summary,
        },
    )
