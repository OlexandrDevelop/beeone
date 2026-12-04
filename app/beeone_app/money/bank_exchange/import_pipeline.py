# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Statement import pipeline of the bank exchange (GRO-283).
Source of truth: docs/гроші/обмін-з-банком.md, "Алгоритм завантаження" (steps 1, 2, 5) and "Поведінка при помилці".

`run_import(run_name)`: parser -> `Bank Statement Line` in state `new` -> summary in `Exchange Log`.
Reading and creating the lines is one transaction: a read error rolls everything back and the journal gets `Failed`.
A row error skips only that row (`Partial`). Duplicates by (bank_account, external_id) are skipped.
After the import the lines are recognized (GRO-286) and the documents are created (GRO-287) with the flags of the run.
"""

import json

import frappe
from frappe.utils import flt, getdate, today

from beeone_app.money.bank_exchange import secrets as secrets_mask
from beeone_app.money.bank_exchange.handlers import get_parser
from beeone_app.money.bank_exchange.settings import SECRET_KEYS, SECRET_REF, _options, secrets_of

LINE = "Bank Statement Line"
SUCCESS = "Success"
PARTIAL = "Partial"
FAILED = "Failed"
SUMMARY = "Завантажено {loaded}, пропущено дублів {skipped_duplicates}, створено документів {created_documents}, помилок {errors}"
ROW_FIELDS = (
    "operation_date",
    "amount",
    "counterparty_iban",
    "counterparty_code",
    "counterparty_name",
    "bank_document_number",
    "payment_purpose",
)


def recognize_lines(run, lines):
    """GRO-286: recognition of the new lines."""
    from beeone_app.money.bank_exchange.recognize import recognize_lines as recognize

    if lines:
        recognize(names=lines)


def create_documents(run, lines):
    """GRO-287: the documents of the lines by the flags of the run. Returns the result of `create_documents`."""
    from beeone_app.money.bank_exchange.create_documents import create_documents as create

    if not lines:
        return {"created_documents": 0, "errors": 0, "error_rows": []}
    return create(
        lines,
        auto_post=run.auto_post,
        create_counterparties=run.create_counterparties,
        matched_only=run.matched_only,
    )


def summary_text(loaded=0, skipped_duplicates=0, created_documents=0, errors=0):
    return SUMMARY.format(
        loaded=loaded, skipped_duplicates=skipped_duplicates, created_documents=created_documents, errors=errors
    )


def status_of(loaded, errors):
    if not errors:
        return SUCCESS
    return PARTIAL if loaded else FAILED


def orchestrate(run):
    """import -> recognize_lines -> create_documents."""
    result = run_import(run.name)
    lines = result.pop("lines", [])
    recognize_lines(run, lines)
    created = create_documents(run, lines) or {}
    result["created_documents"] = created.get("created_documents", 0)
    result["errors"] += created.get("errors", 0)
    _update_log(result, created.get("error_rows", []))
    return result


def run_import(run_name):
    """Import the statement of a Bank Exchange Run. Returns the summary dict (with `log`, `status`, `lines`)."""
    run = frappe.get_doc("Bank Exchange Run", run_name)
    run.validate()
    parse = get_parser(run.statement_format)
    secrets = _secrets(run)

    currency = frappe.db.get_value("Bank Account", run.bank_account, "currency")
    result = {"loaded": 0, "skipped_duplicates": 0, "created_documents": 0, "errors": 0, "lines": []}
    problems = []
    save_point = "bank_import"
    frappe.db.savepoint(save_point)
    previous = frappe.flags.get("bank_import")
    frappe.flags.bank_import = True
    try:
        try:
            rows = parse(run) or []
            _load(run, rows, currency, result, problems)
        except Exception as e:
            frappe.db.rollback(save_point=save_point)
            result.update(loaded=0, skipped_duplicates=0, errors=1, lines=[])
            problems = [{"message": secrets_mask.mask(_message(e), secrets)}]
            result["status"] = FAILED
    finally:
        frappe.flags.bank_import = previous

    if "status" not in result:
        result["status"] = status_of(result["loaded"], result["errors"])
    result["summary"] = summary_text(**{k: result[k] for k in ("loaded", "skipped_duplicates", "created_documents", "errors")})
    details = {
        "summary": result["summary"],
        "loaded": result["loaded"],
        "skipped_duplicates": result["skipped_duplicates"],
        "created_documents": 0,
        "errors": [{"message": secrets_mask.mask(p["message"], secrets), **({"row": p["row"]} if "row" in p else {})} for p in problems],
    }
    result["log"] = _write_log(run, result, details)
    frappe.db.set_value("Bank Exchange Run", run.name, "exchange_log", result["log"], update_modified=False)
    return result


def _load(run, rows, currency, result, problems):
    seen = set()
    for index, row in enumerate(rows, start=1):
        external_id = str((row or {}).get("external_id") or "").strip()
        if external_id and (
            external_id in seen
            or frappe.db.exists(LINE, {"bank_account": run.bank_account, "external_id": external_id})
        ):
            result["skipped_duplicates"] += 1
            continue
        row_point = "bank_import_row"
        frappe.db.savepoint(row_point)
        try:
            doc = _new_line(run, row, external_id, currency)
            doc.insert(ignore_permissions=True)
        except Exception as e:
            frappe.db.rollback(save_point=row_point)
            result["errors"] += 1
            problems.append({"row": index, "message": _message(e)})
            continue
        seen.add(external_id)
        result["loaded"] += 1
        result["lines"].append(doc.name)


def _new_line(run, row, external_id, currency):
    if not external_id:
        frappe.throw("Зовнішній ідентифікатор обов'язковий", frappe.MandatoryError)
    if not row.get("operation_date"):
        frappe.throw("Не вказано дату операції", frappe.MandatoryError)
    if flt(row.get("amount"), 2) == 0:
        frappe.throw("Сума рядка виписки не може бути нульовою")
    if getdate(row["operation_date"]) > getdate(today()):
        frappe.throw("Дата операції не може бути в майбутньому")
    values = {k: row.get(k) for k in ROW_FIELDS}
    return frappe.get_doc(
        {
            "doctype": LINE,
            "bank_account": run.bank_account,
            "currency": currency,
            "external_id": external_id,
            "line_state": "new",
            **values,
        }
    )


def _write_log(run, result, details):
    from frappe.beeone.exchange import FAILED as LOG_FAILED, IMPORT, journal

    return journal(
        "bank_exchange",
        IMPORT,
        result["status"] if result["status"] in (SUCCESS, PARTIAL, LOG_FAILED) else LOG_FAILED,
        rule=run.exchange_rule,
        file_name=run.statement_file,
        reference=run.name,
        created=result["loaded"],
        errors=result["errors"],
        details=details,
    )


def _update_log(result, error_rows=()):
    """Put the number of created documents and the errors of GRO-287 into the journal row and its summary."""
    if not result.get("log"):
        return
    result["summary"] = summary_text(
        **{k: result[k] for k in ("loaded", "skipped_duplicates", "created_documents", "errors")}
    )
    raw = frappe.db.get_value("Exchange Log", result["log"], "details")
    try:
        details = json.loads(raw) if raw else {}
    except ValueError:
        details = {}
    details.update(
        summary=result["summary"],
        created_documents=result["created_documents"],
        errors=list(details.get("errors") or [])
        + [{"row": row["line"], "message": row["message"]} for row in error_rows],
    )
    frappe.db.set_value("Exchange Log", result["log"], "details", json.dumps(details, ensure_ascii=False))
    if error_rows:
        errors = (frappe.db.get_value("Exchange Log", result["log"], "errors") or 0) + len(error_rows)
        frappe.db.set_value("Exchange Log", result["log"], "errors", errors)
        if result.get("status") == SUCCESS:
            result["status"] = PARTIAL
            frappe.db.set_value("Exchange Log", result["log"], "status", PARTIAL)


def _secrets(run):
    """Values of the secrets of the rule: encrypted ones and any plain value under a secret key of the options."""
    found = []
    try:
        found.extend(secrets_of(run.exchange_rule))
    except Exception:
        pass
    options = _options(run.exchange_rule)
    found.extend(options[k] for k in SECRET_KEYS if options.get(k) and options[k] != SECRET_REF)
    return found


def _message(exc):
    return str(exc) or exc.__class__.__name__
