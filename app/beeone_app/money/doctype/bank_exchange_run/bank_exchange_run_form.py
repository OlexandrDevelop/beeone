# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Bank Exchange Run: behaviour of the processing parameters — mode, organization, bank account, format, rule,
period, flags (GRO-281). Choice restrictions and validations are GRO-282.

Source: docs/гроші/обмін-з-банком.md (Поведінка полів › Параметри обробки).
"""

import frappe
from frappe.utils import add_days, getdate, today

from beeone_app.core.choice import choice
from frappe.utils import flt

from beeone_app.core.forms import on_change, on_create, totals
from beeone_app.money.bank_exchange.settings import find_rule, get_settings
from beeone_app.money.doctype.cash_payment.cash_payment_form import allowed_values, main_bank_account

DOCTYPE = "Bank Exchange Run"
MODE_KEY = "bank_exchange_mode"
DEFAULT_MODE = "import_statement"
API_FORMATS = ("privat24", "monobank")
FILE_FORMATS = ("ibank2", "generic")
FALLBACK_DAYS = 7


def is_api_format(fmt):
    """`privat24` and `monobank` work through an API; `ibank2` and `generic` through a file."""
    return fmt in API_FORMATS


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _user_organization():
    from beeone_app.company.settings import get_setting

    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    return organization or get_setting("default_organization")


def _remembered_mode():
    return frappe.defaults.get_user_default(MODE_KEY) or DEFAULT_MODE


def _apply_account_settings(doc):
    """Format, rule and auto post of the exchange settings of the chosen account; empty without a rule."""
    rule = find_rule(_get(doc, "bank_account"))
    doc.exchange_rule = rule
    if rule:
        settings = get_settings(rule)
        doc.statement_format = settings.get("statement_format")
        doc.auto_post = 1 if settings.get("auto_post") else 0
    else:
        doc.statement_format = None


def _default_period(doc):
    """API format: from the day after the last loaded line (a week back without lines) to today."""
    if not is_api_format(_get(doc, "statement_format")):
        doc.period_from = None
        doc.period_to = None
        return
    last = frappe.db.sql(
        "select max(operation_date) from `tabBank Statement Line` where bank_account = %s",
        _get(doc, "bank_account"),
    )[0][0]
    doc.period_from = add_days(last, 1) if last else add_days(today(), -FALLBACK_DAYS)
    doc.period_to = today()


def _clear_orders(doc):
    if hasattr(doc, "set"):
        doc.set("payment_orders", [])


def prepared_orders(bank_account, organization=None):
    """Names of the payment orders of the account in the state «Підготовлено» (GRO-288)."""
    if not bank_account:
        return []
    filters = {"bank_account": bank_account, "order_state": "prepared", "deletion_mark": 0}
    if organization:
        filters["organization"] = organization
    return frappe.get_all("Payment Order", filters=filters, pluck="name", order_by="posting_date, name")


def _fill_orders(doc):
    """Mode «Вивантаження платежів»: all prepared payment orders of the account."""
    _clear_orders(doc)
    if _get(doc, "mode") != "export_payments":
        return
    for name in prepared_orders(_get(doc, "bank_account"), _get(doc, "organization")):
        doc.append("payment_orders", {"payment_order": name})
        _fill_order_row(doc.payment_orders[-1])
    _calc_orders_totals(doc)


def _fill_order_row(row):
    values = frappe.db.get_value(
        "Payment Order", _get(row, "payment_order"), ["document_amount", "counterparty"], as_dict=True
    )
    row.amount = values.document_amount if values else None
    row.counterparty = values.counterparty if values else None


@on_change(DOCTYPE, "payment_orders.payment_order")
def on_change_order(doc, row=None):
    if row is not None:
        _fill_order_row(row)
    _calc_orders_totals(doc)


@totals(DOCTYPE)
def _calc_orders_totals(doc):
    """Count and sum of the payment order rows."""
    rows = _get(doc, "payment_orders", []) or []
    doc.orders_count = len(rows)
    doc.orders_total = flt(sum(flt(_get(r, "amount")) for r in rows), 2)


@on_create(DOCTYPE)
def on_create_bank_exchange_run(doc):
    doc.mode = _remembered_mode()
    doc.organization = _user_organization()
    account = main_bank_account(doc.organization)
    doc.bank_account = account if account and find_rule(account) else None
    doc.statement_file = None
    doc.create_counterparties = 0
    doc.matched_only = 0
    doc.auto_post = 0
    doc.statement_format = None
    doc.exchange_rule = None
    if doc.bank_account:
        _apply_account_settings(doc)
    _default_period(doc)
    _fill_orders(doc)


@on_change(DOCTYPE, "mode")
def on_change_mode(doc, row=None):
    mode = _get(doc, "mode")
    if mode:
        frappe.defaults.set_user_default(MODE_KEY, mode)
    fmt = _get(doc, "statement_format")
    if mode != "import_statement" or not fmt or is_api_format(fmt):
        doc.statement_file = None
    if mode == "import_statement" and fmt and not is_api_format(fmt):
        doc.period_from = None
        doc.period_to = None
    _fill_orders(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    doc.bank_account = None
    doc.exchange_rule = None
    doc.statement_format = None
    doc.statement_file = None
    doc.period_from = None
    doc.period_to = None
    _clear_orders(doc)


@on_change(DOCTYPE, "bank_account")
def on_change_bank_account(doc, row=None):
    _apply_account_settings(doc)
    doc.statement_file = None
    _fill_orders(doc)
    _default_period(doc)


@on_change(DOCTYPE, "statement_format")
def on_change_statement_format(doc, row=None):
    if is_api_format(_get(doc, "statement_format")):
        doc.statement_file = None
        if not _get(doc, "period_from"):
            _default_period(doc)
    else:
        doc.period_from = None
        doc.period_to = None


@on_change(DOCTYPE, "period_from")
def on_change_period_from(doc, row=None):
    _correct_period(doc)


@on_change(DOCTYPE, "period_to")
def on_change_period_to(doc, row=None):
    _correct_period(doc)


PREVIEW_FIELDS = (
    "preview_rows",
    "preview_period_from",
    "preview_period_to",
    "preview_receipts",
    "preview_payments",
    "preview_warnings",
    "preview_error",
)


def _set_preview(doc, preview=None, error=None):
    """Read-only preview of the file: rows, period, turnovers, warnings; the DocType has no columns for it, so the
    values live on the document object for the form and are not saved."""
    preview = preview or {}
    values = {
        "preview_rows": preview.get("rows"),
        "preview_period_from": preview.get("period_from"),
        "preview_period_to": preview.get("period_to"),
        "preview_receipts": preview.get("receipts"),
        "preview_payments": preview.get("payments"),
        "preview_warnings": preview.get("warnings") or [],
        "preview_error": error,
    }
    for key, value in values.items():
        setattr(doc, key, value)


@on_change(DOCTYPE, "statement_file")
def on_change_statement_file(doc, row=None):
    """Parse the chosen file and fill the preview; an error of the file check clears the field and is returned."""
    from beeone_app.money.bank_exchange.file_check import read_statement

    _set_preview(doc)
    if not _get(doc, "statement_file"):
        return None
    try:
        statement = read_statement(doc)
    except frappe.ValidationError as e:
        text = _error_text(e)
        doc.statement_file = None
        _set_preview(doc, error=text)
        frappe.msgprint(text, indicator="red")
        return text
    _set_preview(doc, statement.preview())
    for warning in statement.warnings:
        frappe.msgprint(warning, indicator="orange")
    return None


def _error_text(exc):
    return str(exc) or exc.__class__.__name__


def _correct_period(doc):
    """`period_from` after `period_to`: `period_to` is set equal to `period_from` (the error is GRO-282)."""
    start, end = _get(doc, "period_from"), _get(doc, "period_to")
    if start and end and getdate(start) > getdate(end):
        doc.period_to = start


def read_only_fields(doc=None):
    """Format and rule are changed in the exchange rule of the account."""
    return ["statement_format", "exchange_rule"]


def visible_fields(doc, roles=None):
    """Fields shown by mode and format; `organization` only with several organizations."""
    from beeone_app.company.settings import is_enabled

    mode = _get(doc, "mode", DEFAULT_MODE)
    fmt = _get(doc, "statement_format")
    hidden = set()
    if not is_enabled("use_multiple_organizations"):
        hidden.add("organization")
    if not (mode == "import_statement" and fmt in FILE_FORMATS):
        hidden.add("statement_file")
    if not is_api_format(fmt):
        hidden |= {"period_from", "period_to"}
    if mode != "export_payments":
        hidden.add("payment_orders")
    return {df.fieldname for df in frappe.get_meta(DOCTYPE).fields} - hidden


# ---------------------------------------------------------------- GRO-282: choices

MESSAGE_ORGANIZATION = "Немає доступу до організації"
MESSAGE_ACCOUNT = "Для рахунку не налаштовано обмін з банком"
MESSAGE_RULE = "Правило не відповідає рахунку"
MESSAGE_FORMAT = "Формат {значення} не підтримується правилом обміну"
MESSAGE_ORDER = "Доручення {значення} не в стані „Підготовлено“"


def _configured_bank_accounts():
    """Names of bank accounts that have an exchange rule configured."""
    from beeone_app.money.bank_exchange.settings import _options

    rows = frappe.get_all(
        "Exchange Rule",
        filters={"handler": "bank_exchange"},
        fields=["name", "options"],
    )
    accounts = set()
    for row in rows:
        acc = _options(row).get("bank_account")
        if acc:
            accounts.add(acc)
    return accounts


@choice(DOCTYPE, "organization", message=MESSAGE_ORGANIZATION)
def organization_choice(doc, row=None):
    """The organizations of the access kind «Організації» (User Permission) of the session user."""
    allowed = allowed_values("Organization")
    return {} if allowed is None else {"name": ["in", allowed or [""]]}


@choice(DOCTYPE, "bank_account", message=MESSAGE_ACCOUNT)
def bank_account_choice(doc, row=None):
    """Open bank accounts of the organization that have an exchange rule configured."""
    filters = {"is_closed": 0}
    org = _get(doc, "organization")
    if org:
        filters["owner"] = org
    accounts = _configured_bank_accounts()
    filters["name"] = ["in", list(accounts) or [""]]
    return filters


@choice(DOCTYPE, "exchange_rule", message=MESSAGE_RULE)
def exchange_rule_choice(doc, row=None):
    """Active exchange rules of the chosen bank account and format."""
    from beeone_app.money.bank_exchange.settings import _options

    account = _get(doc, "bank_account")
    fmt = _get(doc, "statement_format")
    filters = {"handler": "bank_exchange", "enabled": 1}
    rows = frappe.get_all("Exchange Rule", filters=filters, fields=["name", "options", "enabled"])
    matching = []
    for r in rows:
        opts = _options(r)
        if account and opts.get("bank_account") != account:
            continue
        if fmt and opts.get("statement_format") != fmt:
            continue
        matching.append(r["name"])
    return {"name": ["in", matching or [""]]}


@choice(DOCTYPE, "statement_format", message=MESSAGE_FORMAT)
def statement_format_choice(doc, row=None):
    """Formats for which an exchange handler is registered."""
    from frappe.beeone.exchange import handlers
    from beeone_app.money.enums import BANK_STATEMENT_FORMAT

    registered = handlers()
    all_formats = [code for code, _label in BANK_STATEMENT_FORMAT]
    allowed = [code for code in all_formats if code in registered]
    return {"name": ["in", allowed or [""]]}



@choice(DOCTYPE, "payment_orders.payment_order", message=MESSAGE_ORDER)
def payment_order_choice(doc, row=None):
    """Payment orders of this account and organization in the state «Підготовлено»."""
    filters = {"order_state": "prepared", "bank_account": _get(doc, "bank_account")}
    if _get(doc, "organization"):
        filters["organization"] = _get(doc, "organization")
    return filters
