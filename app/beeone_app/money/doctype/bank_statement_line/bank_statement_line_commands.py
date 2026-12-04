# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Commands of the Bank Statement Line list (GRO-269).
Source of truth: docs/гроші/рядок-банківської-виписки.md, "Форми", "Права", "Поведінка полів › Стан".

Every command takes the selected line names and returns a summary
`{processed, skipped, errors, error_rows: [{line, message}]}` (+ the result of the delegated processing as `details`).
Only «Бухгалтер-обліковець», «Керівник» and «Адміністратор» may run them. The algorithms themselves are
GRO-286 (recognize), GRO-287 (create documents) and GRO-289 (cancel import).
"""

import json

import frappe
from frappe import _

LINE = "Bank Statement Line"
ROLES = ("Бухгалтер-обліковець", "Керівник", "Адміністратор")
COMMANDS = ("recognize", "create_documents", "skip", "return", "cancel_import")


def _check_role():
    user = frappe.session.user
    if user == "Administrator" or set(ROLES) & set(frappe.get_roles(user)):
        return
    frappe.throw(_("Немає права виконувати команди рядків виписки"), frappe.PermissionError)


def _names(names):
    if isinstance(names, str):
        names = json.loads(names) if names.strip().startswith("[") else [n.strip() for n in names.split(",") if n.strip()]
    return list(dict.fromkeys(names or []))


def _summary(processed=0, skipped=0, error_rows=None, **details):
    error_rows = error_rows or []
    result = {"processed": processed, "skipped": skipped, "errors": len(error_rows), "error_rows": error_rows}
    if details:
        result["details"] = details
    return result


def _states(names):
    return dict(frappe.get_all(LINE, filters={"name": ["in", names]}, fields=["name", "line_state"], as_list=True))


@frappe.whitelist()
def available_commands():
    """The commands the current user may run; the form and list show the buttons from this."""
    user = frappe.session.user
    return list(COMMANDS) if user == "Administrator" or set(ROLES) & set(frappe.get_roles(user)) else []


@frappe.whitelist()
def recognize(names):
    """«Розпізнати»: GRO-286 for the selected lines in state `new`; the others are skipped."""
    _check_role()
    from beeone_app.money.bank_exchange.recognize import recognize_lines

    names = _names(names)
    new = [n for n, state in _states(names).items() if state == "new"]
    result = recognize_lines(new) if new else {"recognized": 0, "unrecognized": 0, "failed": 0}
    failed = result.get("failed", 0)
    error_rows = [{"line": None, "message": _("Не вдалося розпізнати рядків: {0}").format(failed)}] if failed else []
    return _summary(len(new) - failed, len(names) - len(new), error_rows, **result)


@frappe.whitelist()
def create_documents(names, matched_only=1, auto_post=0, create_counterparties=0):
    """«Створити документи»: GRO-287 for the selected lines (`matched`; with matched_only off also `new`)."""
    _check_role()
    from beeone_app.money.bank_exchange.create_documents import create_documents as create

    names = _names(names)
    result = create(
        names, auto_post=auto_post, create_counterparties=create_counterparties, matched_only=matched_only
    )
    return _summary(
        result["created_documents"],
        len(names) - result["created_documents"] - result["errors"],
        result["error_rows"],
        documents=result["documents"],
    )


def _each(names, action):
    error_rows, processed = [], 0
    for name in names:
        point = "bank_line_command"
        frappe.db.savepoint(point)
        try:
            action(name)
            processed += 1
        except frappe.DoesNotExistError:
            frappe.db.rollback(save_point=point)
            error_rows.append({"line": name, "message": _("Рядок {0} не знайдено").format(name)})
        except Exception as e:
            frappe.db.rollback(save_point=point)
            error_rows.append({"line": name, "message": _clean(e)})
            frappe.local.message_log = []
    return processed, error_rows


def _clean(error):
    return str(error).strip()


@frappe.whitelist()
def skip(names):
    """«Пропустити»: new/matched -> skipped; a line with a document is rejected with the reason."""
    _check_role()
    from beeone_app.money.doctype.bank_statement_line.bank_statement_line_form import skip_line

    names = _names(names)
    already = [n for n, state in _states(names).items() if state == "skipped"]
    processed, error_rows = _each([n for n in names if n not in already], skip_line)
    return _summary(processed, len(already), error_rows)


@frappe.whitelist()
def return_lines(names):
    """«Повернути»: skipped -> matched (counterparty set) or new; other states are left as they are."""
    _check_role()
    from beeone_app.money.doctype.bank_statement_line.bank_statement_line_form import return_line

    names = _names(names)
    skipped = [n for n, state in _states(names).items() if state == "skipped"]
    processed, error_rows = _each(skipped, return_line)
    return _summary(processed, len(names) - len(skipped) - len(error_rows), error_rows)


@frappe.whitelist()
def cancel_import_lines(names):
    """«Скасувати завантаження»: GRO-289 for the selected lines; a line with a document stays and goes to the errors."""
    _check_role()
    from beeone_app.money.bank_exchange.cancel_import import cancel_import

    names = _names(names)
    result = cancel_import(names=names)
    error_rows = [{"line": e.get("line"), "message": e.get("message")} for e in result["errors"]]
    return _summary(
        result["deleted_lines"],
        len(names) - result["deleted_lines"] - len(error_rows),
        error_rows,
        deleted_documents=result["deleted_documents"],
    )
