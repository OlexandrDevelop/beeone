# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header field behaviour of the Bank Statement Line form (GRO-267, FND-004).

Source of truth: docs/гроші/рядок-банківської-виписки.md, "Поведінка полів › Шапка".
Value checks on write are GRO-268 (check_write, check_document, check_delete); list commands and colours are GRO-269.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "Bank Statement Line"
STATES = ("new", "matched", "posted", "skipped")
# the fields that only the bank exchange processing writes
PROTECTED_FIELDS = (
    "name",
    "bank_account",
    "operation_date",
    "amount",
    "currency",
    "counterparty_iban",
    "counterparty_code",
    "counterparty_name",
    "bank_document_number",
    "payment_purpose",
    "external_id",
    "document_type",
    "document",
    "error_message",
)
# editable until the document is created
POSTED_LOCKED_FIELDS = ("counterparty", "contract")


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _set(doc, key, value):
    if hasattr(doc, "set"):
        doc.set(key, value)
    else:
        setattr(doc, key, value)


def read_only_fields(doc):
    """Fields that are read only in the form: the protected ones; counterparty and contract once a document is created."""
    fields = list(PROTECTED_FIELDS)
    if _get(doc, "line_state") == "posted":
        fields += POSTED_LOCKED_FIELDS
    return fields


def protected_field_label(fieldname):
    meta = frappe.get_meta(DOCTYPE)
    field = meta.get_field(fieldname)
    return _(field.label) if field else fieldname


def check_protected_fields(doc):
    """Server side of the read-only fields: a change outside the exchange processing is rejected."""
    if frappe.flags.get("bank_import") or doc.is_new():
        return
    before = doc.get_doc_before_save()
    if not before:
        return
    for fieldname in PROTECTED_FIELDS:
        if fieldname == "name":
            continue
        if _normalize(doc.get(fieldname)) != _normalize(before.get(fieldname)):
            frappe.throw(_("Поле „{0}“ рядка виписки змінювати не можна").format(protected_field_label(fieldname)))


def _normalize(value):
    if value in (None, ""):
        return None
    if isinstance(value, float):
        return round(value, 2)
    return value


def check_state_change(doc):
    """Manual state moves: skipped <-> new/matched; posted is set and removed by the system only."""
    if frappe.flags.get("bank_import") or doc.is_new():
        return
    before = doc.get_doc_before_save()
    if not before:
        return
    old, new = before.get("line_state"), doc.get("line_state")
    if old == new:
        if old == "posted":
            for fieldname in POSTED_LOCKED_FIELDS:
                if _normalize(doc.get(fieldname)) != _normalize(before.get(fieldname)):
                    frappe.throw(_("Рядок вже використано документом {0}").format(before.get("document")))
        return
    if old == "posted" and new == "skipped":
        frappe.throw(_("Рядок вже використано документом {0}").format(before.get("document")))
    if old == "posted" or new == "posted":
        frappe.throw(_("Стан „Створено документ“ встановлюється лише системою"))
    if "skipped" not in (old, new):
        # new <-> matched follows the counterparty, it is not set by hand
        _apply_counterparty_state(doc)


def _apply_counterparty_state(doc):
    state = _get(doc, "line_state")
    counterparty = _get(doc, "counterparty")
    if counterparty and state == "new":
        _set(doc, "line_state", "matched")
    elif not counterparty and state == "matched":
        _set(doc, "line_state", "new")


@on_create(DOCTYPE)
def on_create_line(doc):
    doc.line_state = "new"
    account = _get(doc, "bank_account")
    if account:
        currency = frappe.db.get_value("Bank Account", account, "currency")
        if currency:
            doc.currency = currency


@on_copy(DOCTYPE)
def on_copy_line(doc, source):
    frappe.throw(_("Копіювання рядка виписки заборонене"))


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    if _get(doc, "line_state") == "posted":
        return
    contract = _get(doc, "contract")
    if contract:
        owner = frappe.db.get_value("Counterparty Contract", contract, "counterparty")
        if owner != _get(doc, "counterparty"):
            _set(doc, "contract", None)
    _apply_counterparty_state(doc)


def _line(line):
    return frappe.get_doc(DOCTYPE, line) if isinstance(line, str) else line


def _write(line, values):
    """System writes bypass the read-only guards of validate."""
    frappe.db.set_value(DOCTYPE, line.name, values)
    line.update(values)


@frappe.whitelist()
def skip_line(line_name):
    """Command «Пропустити»: new/matched -> skipped; a line with a created document cannot be skipped."""
    line = frappe.get_doc(DOCTYPE, line_name)
    line.check_permission("write")
    if line.line_state == "posted":
        frappe.throw(_("Рядок вже використано документом {0}").format(line.document))
    _write(line, {"line_state": "skipped"})
    return line.line_state


@frappe.whitelist()
def return_line(line_name):
    """Command «Повернути»: skipped -> matched when the counterparty is set, else new."""
    line = frappe.get_doc(DOCTYPE, line_name)
    line.check_permission("write")
    if line.line_state == "posted":
        frappe.throw(_("Рядок вже використано документом {0}").format(line.document))
    if line.line_state != "skipped":
        return line.line_state
    _write(line, {"line_state": "matched" if line.counterparty else "new"})
    return line.line_state


def release_line(line_name):
    """A created document was cancelled or deleted: the line is matched again (called by the document tasks and GRO-289)."""
    line = frappe.get_doc(DOCTYPE, line_name)
    _write(line, {"document_type": None, "document": None, "line_state": "matched"})


def set_error(line, text):
    """Records why creating or posting the document failed (line: name or document)."""
    line = _line(line)
    _write(line, {"error_message": text})


def clear_error(line):
    """A successful creation clears the error."""
    line = _line(line)
    _write(line, {"error_message": None})


# ---------------------------------------------------------------- checks on write (GRO-268)

DOCUMENT_BY_SIGN = {1: "Bank Receipt", -1: "Bank Payment"}


@choice(DOCTYPE, "bank_account")
def bank_account_choice(doc, row=None):
    return {"owner_doctype": "Organization", "owner": ["is", "set"]}


@choice(DOCTYPE, "counterparty")
def counterparty_choice(doc, row=None):
    from beeone_app.counterparties.access import allowed_access_groups

    filters = {"is_group": 0}
    groups = allowed_access_groups()
    if groups is not None:
        filters["access_group"] = ["in", list(groups) + [""]]
    return filters


@choice(DOCTYPE, "contract", message="Договір не належить контрагенту / організації")
def contract_choice(doc, row=None):
    filters = {"counterparty": _get(doc, "counterparty") or ""}
    owner = _account_owner(_get(doc, "bank_account"))
    if owner:
        filters["organization"] = owner
    return filters


def _account_owner(account):
    if not account:
        return None
    return frappe.db.get_value("Bank Account", account, "owner")


def _is_valid(validator, value):
    """A validator of beeone_validators raises on a bad value; the failure is the answer here, not an error."""
    log = len(frappe.local.message_log or [])
    try:
        validator(value)
        return True
    except Exception:
        return False
    finally:
        del frappe.local.message_log[log:]


def _set_flag(doc, fieldname, invalid):
    # the flag fields are part of the DocType; a site that has not got them yet is not broken by the check
    if frappe.get_meta(DOCTYPE).has_field(fieldname):
        doc.set(fieldname, 1 if invalid else 0)


def check_write(doc):
    """Value checks of the header: account, date, amount, currency, external id, IBAN/code flags, counterparty, contract."""
    _check_account(doc)
    _check_date(doc)
    if doc.amount is None or flt(doc.amount, 2) == 0:
        frappe.throw(_("Сума рядка виписки не може бути нульовою"))
    _check_currency(doc)
    if not (doc.external_id or "").strip():
        frappe.throw(_("Зовнішній ідентифікатор обов'язковий"), frappe.MandatoryError)
    _check_requisites(doc)
    _check_counterparty(doc)
    _check_contract(doc)


def _check_account(doc):
    if not doc.bank_account:
        frappe.throw(_("Банківський рахунок обов'язковий"), frappe.MandatoryError)
    owner_doctype, owner = frappe.db.get_value("Bank Account", doc.bank_account, ["owner_doctype", "owner"])
    if owner_doctype != "Organization" or not owner:
        frappe.throw(_("Рахунок не належить жодній організації"))
    from beeone_app.money.doctype.bank_statement_line.bank_statement_line import _allowed_organizations

    organizations = _allowed_organizations(frappe.session.user)
    if organizations is not None and owner not in organizations:
        frappe.throw(_("Немає доступу до організації {0}").format(owner), frappe.PermissionError)


def _check_date(doc):
    if not doc.operation_date:
        frappe.throw(_("Дата операції обов'язкова"), frappe.MandatoryError)
    if getdate(doc.operation_date) > getdate(nowdate()):
        frappe.throw(_("Дата операції в майбутньому"))
    if frappe.get_meta("Bank Account").has_field("opening_date"):
        opening = frappe.db.get_value("Bank Account", doc.bank_account, "opening_date")
        if opening and getdate(doc.operation_date) < getdate(opening):
            frappe.throw(_("Дата операції раніше відкриття рахунку"))


def _check_currency(doc):
    account_currency = frappe.db.get_value("Bank Account", doc.bank_account, "currency")
    if doc.currency != account_currency:
        frappe.throw(_("Валюта виписки не збігається з валютою рахунку"))


def _check_requisites(doc):
    """Bad IBAN / code are kept, the flags tell the recognition (GRO-286) to skip the step."""
    from beeone_app.core.localization import validate_edrpou, validate_iban, validate_rnokpp

    iban = (doc.counterparty_iban or "").strip()
    _set_flag(doc, "iban_invalid", bool(iban) and not _is_valid(validate_iban, iban))
    code = (doc.counterparty_code or "").strip()
    validator = validate_rnokpp if len(code) == 10 else validate_edrpou
    _set_flag(doc, "code_invalid", bool(code) and not _is_valid(validator, code))


def _check_counterparty(doc):
    if not doc.counterparty:
        return
    is_group, group = frappe.db.get_value("Counterparty", doc.counterparty, ["is_group", "access_group"])
    if is_group:
        frappe.throw(_("Не можна вибрати групу „{0}“").format(doc.counterparty))
    from beeone_app.counterparties.access import allowed_access_groups

    allowed = allowed_access_groups()
    if group and allowed is not None and group not in allowed:
        frappe.throw(_("Немає доступу до контрагента {0}").format(doc.counterparty), frappe.PermissionError)


def _check_contract(doc):
    if not doc.contract:
        return
    owner, organization = frappe.db.get_value("Counterparty Contract", doc.contract, ["counterparty", "organization"])
    if owner != doc.counterparty or organization != _account_owner(doc.bank_account):
        frappe.throw(_("Договір не належить контрагенту / організації"))


def check_document(doc):
    """The created document: type by the sign of the amount, state consistency, one line per document."""
    if doc.document_type:
        expected = DOCUMENT_BY_SIGN[1 if flt(doc.amount) > 0 else -1]
        if doc.document_type != expected:
            frappe.throw(_("Документ не відповідає знаку суми рядка виписки"))
    if doc.line_state == "posted" and not doc.document:
        frappe.throw(_("Стан „Створено документ“ можливий лише з документом"))
    if doc.document and doc.line_state != "posted":
        frappe.throw(_("Створений документ можливий лише у стані „Створено документ“"))
    if doc.document:
        other = frappe.db.exists(
            DOCTYPE, {"document_type": doc.document_type, "document": doc.document, "name": ["!=", doc.name or ""]}
        )
        if other:
            frappe.throw(_("Рядок вже використано документом {0}").format(doc.document))


def check_delete(doc):
    """Deleting is allowed only to the «Скасувати завантаження» processing (bank_import) and only without a document."""
    if not frappe.flags.get("bank_import"):
        frappe.throw(_("Видаляти рядки виписки можна лише командою «Скасувати завантаження»"), frappe.PermissionError)
    if doc.document:
        frappe.throw(_("Рядок вже використано документом {0}").format(doc.document))
