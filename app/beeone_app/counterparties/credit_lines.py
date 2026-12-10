# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Counterparty Contract: the table «Кредитні лінії», the payment terms and the legacy fields (T-2779).

Source of truth: docs/контрагенти/договори-контрагентів.md (ТЧ «Кредитні лінії», А5, А6). One row per currency; the
legacy `credit_limit` (the line in the settlement currency) and `payment_term_days` (the last offset of the terms) are
computed on save, an old value written through the API or an import becomes a line / terms.
"""

from decimal import Decimal

import frappe
from frappe import _

TABLE = "credit_lines"
LINE_DOCTYPE = "Contract Credit Line"
LINE_FIELDS = ("currency", "credit_limit", "control_overdue", "allowed_overdue_days", "control_mode", "valid_from", "valid_to")
NO_CONTROL, WARNING, BLOCK = "no_control", "warning", "block"
MAX_OVERDUE_DAYS = 999
CUSTOMER = "with_customer"


def default_mode() -> str:
    """The mode of a new line: the constant «Контроль ліміту заборгованості» (Попередження → warning, else block)."""
    from beeone_app.company.settings import get_setting

    try:
        value = get_setting("credit_limit_control")
    except Exception:
        value = None
    return WARNING if value == "Попередження" else BLOCK


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _stored_lines(name) -> list[dict]:
    return frappe.get_all(
        LINE_DOCTYPE,
        filters={"parent": name, "parenttype": "Counterparty Contract", "parentfield": TABLE},
        fields=list(LINE_FIELDS),
        order_by="idx asc",
    )


def keep_lines(doc):
    """A user without the right to change the debt limit keeps the stored lines (as the legacy `credit_limit`)."""
    if doc.is_new():
        stored = []
    else:
        stored = _stored_lines(doc.name)
    current = [{field: row.get(field) for field in LINE_FIELDS} for row in doc.get(TABLE) or []]
    if _normalized(current) == _normalized(stored):
        return
    doc.set(TABLE, [dict(row) for row in stored])


def _normalized(rows) -> list[tuple]:
    result = []
    for row in rows:
        result.append(
            (
                row.get("currency") or "",
                _dec(row.get("credit_limit")),
                int(row.get("control_overdue") or 0),
                int(row.get("allowed_overdue_days") or 0),
                row.get("control_mode") or "",
                str(row.get("valid_from") or ""),
                str(row.get("valid_to") or ""),
            )
        )
    return result


def validate_lines(doc):
    seen = set()
    for no, row in enumerate(doc.get(TABLE) or [], start=1):
        if not row.currency:
            frappe.throw(_("Не заповнено валюту кредитної лінії в рядку {0}").format(no))
        if row.currency in seen:
            frappe.throw(_("Валюта „{0}“ повторюється в кредитних лініях договору").format(row.currency))
        seen.add(row.currency)
        if _dec(row.credit_limit) < 0:
            frappe.throw(_("Ліміт кредитної лінії не може бути відʼємним (рядок {0})").format(no))
        if not 0 <= int(row.allowed_overdue_days or 0) <= MAX_OVERDUE_DAYS:
            frappe.throw(_("Допустиме прострочення має бути від 0 до 999 днів (рядок {0})").format(no))
        if row.valid_from and row.valid_to and frappe.utils.getdate(row.valid_to) < frappe.utils.getdate(row.valid_from):
            frappe.throw(_("Кінець дії кредитної лінії раніше початку (рядок {0})").format(no))
        if not row.control_mode:
            row.control_mode = default_mode()


def _changed(doc, field) -> bool:
    if doc.is_new():
        return True
    before = frappe.db.get_value(doc.doctype, doc.name, field)
    return _dec(before) != _dec(doc.get(field))


def _settlement_currency(doc):
    if doc.settlement_currency:
        return doc.settlement_currency
    from beeone_app.company.settings import get_setting

    return get_setting("accounting_currency")


def sync_legacy(doc):
    """А5: the legacy fields from the lines and the terms; an old value without the new structure becomes it."""
    from beeone_app.counterparties.doctype.payment_terms.payment_terms import last_offset, terms_for_days

    currency = _settlement_currency(doc)
    if not doc.get(TABLE) and _dec(doc.credit_limit) > 0 and _changed(doc, "credit_limit"):
        doc.append(TABLE, {"currency": currency, "credit_limit": doc.credit_limit, "control_mode": default_mode(), "control_overdue": 0})
    if doc.contract_kind == CUSTOMER:
        line = next((row for row in doc.get(TABLE) or [] if row.currency == currency), None)
        doc.credit_limit = float(line.credit_limit or 0) if line else 0
    else:
        doc.credit_limit = 0
    days = int(doc.payment_term_days or 0)
    if not doc.payment_terms and days > 0 and _changed(doc, "payment_term_days"):
        doc.payment_terms = terms_for_days(days)
    if doc.payment_terms:
        doc.payment_term_days = last_offset(doc.payment_terms)
    elif not doc.is_new() and frappe.db.get_value(doc.doctype, doc.name, "payment_terms"):
        doc.payment_term_days = 0


def active_lines(contract, date=None) -> list:
    """The lines of the contract in force on `date` (an empty bound is open)."""
    date = frappe.utils.getdate(date or frappe.utils.today())
    rows = frappe.get_all(
        LINE_DOCTYPE,
        filters={"parent": contract, "parenttype": "Counterparty Contract", "parentfield": TABLE},
        fields=list(LINE_FIELDS),
        order_by="idx asc",
    )
    result = []
    for row in rows:
        if row.valid_from and frappe.utils.getdate(row.valid_from) > date:
            continue
        if row.valid_to and frappe.utils.getdate(row.valid_to) < date:
            continue
        result.append(row)
    return result
