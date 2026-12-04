"""GRO-353: Bank Journal (1C: журнал «Банковские выписки»; docs/гроші/звіт-банківський-журнал.md).

Rows: bank account -> day -> documents (by time and number). The source is the Cash Balance register
(cash_kind bank, amounts in the account currency), the document fields come from Bank Receipt / Bank Payment.
The day row carries the day's totals and `opening` / `closing` of the register; the document rows carry
`receipt` / `payment`. Variants «Журнал за рахунком» and «Лише надходження»; Excel/PDF export.
"""

import json

import frappe
from frappe.utils import flt, getdate, today

DIRECTIONS = ("all", "receipt", "expense")
VARIANT_MAIN = "Журнал за рахунком"
VARIANT_RECEIPTS = "Лише надходження"
VARIANTS = (VARIANT_MAIN, VARIANT_RECEIPTS)
TITLE = "Банківський журнал"
DOCTYPES = ("Bank Receipt", "Bank Payment")
MESSAGE_REQUIRED = "Вкажіть організацію і період звіту"
MESSAGE_PERIOD_ORDER = "Дата початку періоду пізніша за дату кінця"
MESSAGE_DIRECTION = "Невірний напрям"
MESSAGE_VARIANT = "Невідомий варіант звіту"
MESSAGE_ORGANIZATION = "Організація недоступна"
MESSAGE_ACCOUNT = "Банківський рахунок не належить організації"
DIRECTION_LABELS = {"all": "Усі", "receipt": "Надходження", "expense": "Списання"}


def list_variants():
    return list(VARIANTS)


def apply_variant(filters):
    """Preset `filters` (a frappe._dict) by the chosen variant; returns the same dict."""
    variant = filters.get("variant")
    if not variant:
        return filters
    if variant not in VARIANTS:
        frappe.throw(MESSAGE_VARIANT)
    if variant == VARIANT_RECEIPTS:
        filters.direction = "receipt"
    return filters


def get_default_filters():
    current = getdate(today())
    return {"date_from": current.replace(day=1), "date_to": current, "direction": "all"}


def _allowed_organizations():
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    return [entry.get("doc") for entry in entries] if entries else None


def validate_filters(filters):
    filters = apply_variant(frappe._dict(filters or {}))
    if not filters.get("direction"):
        filters.direction = "all"
    if not (filters.get("organization") and filters.get("date_from") and filters.get("date_to")):
        frappe.throw(MESSAGE_REQUIRED)
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(MESSAGE_PERIOD_ORDER)
    if filters.direction not in DIRECTIONS:
        frappe.throw(MESSAGE_DIRECTION)
    allowed = _allowed_organizations()
    if allowed is not None and filters.organization not in allowed:
        frappe.throw(MESSAGE_ORGANIZATION)
    if filters.get("bank_account"):
        owner_type, owner = frappe.db.get_value("Bank Account", filters.bank_account, ["owner_type", "owner"]) or (None, None)
        if owner_type == "organization" and owner != filters.organization:
            frappe.throw(MESSAGE_ACCOUNT)
    return filters


def get_columns(filters=None):
    money = {"fieldtype": "Float", "precision": 2, "width": 130}
    return [
        {"fieldname": "bank_account", "label": "Bank Account", "fieldtype": "Link", "options": "Bank Account", "width": 160},
        {"fieldname": "posting_date", "label": "Date", "fieldtype": "Date", "width": 100},
        {"fieldname": "document", "label": "Document", "fieldtype": "Dynamic Link", "options": "document_type", "width": 170},
        {"fieldname": "document_type", "label": "Document Type", "fieldtype": "Data", "hidden": 1},
        {"fieldname": "operation_kind", "label": "Operation Kind", "fieldtype": "Data", "width": 150},
        {"fieldname": "counterparty", "label": "Counterparty", "fieldtype": "Data", "width": 180},
        {"fieldname": "payment_purpose", "label": "Payment Purpose", "fieldtype": "Data", "width": 240},
        {"fieldname": "receipt", "label": "Receipt", **money},
        {"fieldname": "payment", "label": "Payment", **money},
        {"fieldname": "opening", "label": "Opening Balance", **money},
        {"fieldname": "closing", "label": "Closing Balance", **money},
    ]


def _register(filters):
    """Bank rows of the Cash Balance register up to date_to, in the account currency, under row permissions."""
    conditions = [
        ["organization", "=", filters.organization],
        ["cash_kind", "=", "bank"],
        ["posting_date", "<=", filters.date_to],
    ]
    if filters.get("bank_account"):
        conditions.append(["cash_account", "=", filters.bank_account])
    return frappe.get_list(
        "Cash Balance",
        filters=conditions,
        fields=[
            "cash_account", "posting_date", "posting_time", "registrar_type", "registrar", "counterparty",
            "direction", "amount_currency",
        ],
        order_by="posting_date, posting_time, registrar, line_no",
        limit_page_length=0,
    )


def _documents(rows):
    """{(doctype, name): {operation_kind, payment_purpose}} of the documents the rows come from."""
    names = {}
    for row in rows:
        if row.registrar_type in DOCTYPES:
            names.setdefault(row.registrar_type, set()).add(row.registrar)
    result = {}
    for doctype, docs in names.items():
        for doc in frappe.get_all(
            doctype, filters={"name": ["in", list(docs)]}, fields=["name", "operation_kind", "payment_purpose"]
        ):
            result[(doctype, doc.name)] = doc
    return result


def _kind_label(doctype, value):
    return frappe._(value) if value else ""


def _counterparty_title(name):
    if not name:
        return ""
    return frappe.db.get_value("Counterparty", name, "counterparty_name") or name


def _build(filters):
    """{account: {day: {"opening", "closing", "docs": [..]}}} with the register balances chained by day."""
    date_from, date_to = getdate(filters.date_from), getdate(filters.date_to)
    rows = _register(filters)
    docs_meta = _documents([r for r in rows if getdate(r.posting_date) >= date_from])
    accounts = {}
    balance = {}
    for row in rows:
        account, day = row.cash_account, getdate(row.posting_date)
        amount = flt(row.amount_currency, 2)
        if day < date_from:
            balance[account] = balance.get(account, 0) + amount
            continue
        days = accounts.setdefault(account, {})
        slot = days.setdefault(day, {"net": 0, "docs": {}})
        slot["net"] += amount
        key = (row.registrar_type, row.registrar)
        doc = slot["docs"].setdefault(
            key,
            {
                "posting_time": str(row.posting_time or ""),
                "document_type": row.registrar_type,
                "document": row.registrar,
                "counterparty": row.counterparty,
                "receipt": 0,
                "payment": 0,
            },
        )
        if row.direction == "receipt":
            doc["receipt"] += amount
        else:
            doc["payment"] += -amount
    # balances chain over the days of every account
    for account, days in accounts.items():
        running = balance.get(account, 0)
        for day in sorted(days):
            days[day]["opening"] = running
            running += days[day]["net"]
            days[day]["closing"] = running
    return accounts, docs_meta


def _keep(doc, meta, filters):
    if filters.direction == "receipt" and not doc["receipt"]:
        return False
    if filters.direction == "expense" and not doc["payment"]:
        return False
    if filters.get("operation_kind") and (meta or {}).get("operation_kind") != filters.operation_kind:
        return False
    return True



def _default_organization():
    """The main organization of the user, else the one of the accounting settings, else the first one."""
    from beeone_app.company.settings import get_setting

    return (
        frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
        or get_setting("default_organization")
        or frappe.db.get_value("Organization", {}, "name")
    )

REPORT = "Bank Journal"


def get_report_structure(filters=None):
    """The tab «Структура»: bank account → day → documents, as the journal is by default; the resources are the
    receipt over the payment and the balance at the start of the day over the one at its end."""
    from beeone_app.ledger.report import structure

    return structure.declare(
        [
            ("bank_account", "Bank Account"),
            ("day", "Date"),
            ("operation_kind", "Operation Kind"),
            ("counterparty", "Counterparty"),
            ("document", "Document"),
        ],
        ["bank_account", "day", "document"],
        [
            ("turnover", "Turnover", (("receipt", "Receipt"), ("payment", "Payment"))),
            ("balance", "Balance", (("opening", "Opening Balance"), ("closing", "Closing Balance"))),
        ],
    )


def _grouped(accounts, meta, filters, chosen):
    """The documents under the levels the user chose with the receipt and payment of every group; the balances of
    the register belong to an account and a day, so only the journal by default shows them."""
    from beeone_app.finance.report import levels

    rows = []
    for account in sorted(accounts):
        for day in sorted(accounts[account]):
            docs = sorted(accounts[account][day]["docs"].values(), key=lambda d: (d["posting_time"], d["document"]))
            for d in docs:
                info = meta.get((d["document_type"], d["document"])) or {}
                if not _keep(d, info, filters):
                    continue
                rows.append(
                    {
                        "bank_account": account,
                        "posting_date": day,
                        "document": d["document"],
                        "document_type": d["document_type"],
                        "operation_kind": _kind_label(d["document_type"], info.get("operation_kind")),
                        "counterparty": _counterparty_title(d["counterparty"]),
                        "payment_purpose": info.get("payment_purpose") or "",
                        "receipt": flt(d["receipt"], 2),
                        "payment": flt(d["payment"], 2),
                    }
                )
    dimensions = {
        "bank_account": levels.link("bank_account", "Bank Account"),
        "day": (lambda r: r["posting_date"], lambda r: r["posting_date"].strftime("%d.%m.%Y")),
        "operation_kind": levels.by_field("operation_kind"),
        "counterparty": levels.by_field("counterparty"),
    }
    return levels.group_rows(rows, chosen, dimensions, {"receipt": "sum", "payment": "sum"}, detail="document")


def report_rows(filters=None, settings=None):
    """(columns, rows) of the journal with the levels the user chose (the tab «Структура»), resources as columns."""
    from beeone_app.finance.report import levels
    from beeone_app.ledger.report import structure

    filters = frappe._dict(filters or {})
    if not filters.get("organization") or not filters.get("date_from"):
        default_org = _default_organization()
        if not filters.get("organization") and default_org:
            filters.organization = default_org
        if not filters.get("date_from"):
            current = getdate(today())
            filters.date_from = current.replace(day=1)
        if not filters.get("date_to"):
            filters.date_to = today()
        if not filters.get("organization") or not filters.get("date_from"):
            return get_columns(filters), []
    filters = validate_filters(filters)
    accounts, meta = _build(filters)
    settings = settings or structure.settings_of(REPORT)
    chosen = levels.chosen(get_report_structure(filters), settings)
    grouped = _grouped(accounts, meta, filters, chosen) if chosen else None
    if grouped is not None:
        return [levels.group_column(), *get_columns(filters)], grouped
    data = []
    for account in sorted(accounts):
        days = accounts[account]
        account_rows, total_receipt, total_payment = [], 0, 0
        for day in sorted(days):
            slot = days[day]
            docs = sorted(slot["docs"].values(), key=lambda d: (d["posting_time"], d["document"]))
            docs = [d for d in docs if _keep(d, meta.get((d["document_type"], d["document"])), filters)]
            if not docs:
                continue
            receipt = sum(d["receipt"] for d in docs)
            payment = sum(d["payment"] for d in docs)
            total_receipt += receipt
            total_payment += payment
            account_rows.append(
                {
                    "bank_account": account,
                    "posting_date": day,
                    "indent": 1,
                    "is_total": 1,
                    "bold": 1,
                    "receipt": flt(receipt, 2),
                    "payment": flt(payment, 2),
                    "opening": flt(slot["opening"], 2),
                    "closing": flt(slot["closing"], 2),
                }
            )
            for d in docs:
                info = meta.get((d["document_type"], d["document"])) or {}
                account_rows.append(
                    {
                        "bank_account": account,
                        "posting_date": day,
                        "indent": 2,
                        "document": d["document"],
                        "document_type": d["document_type"],
                        "operation_kind": _kind_label(d["document_type"], info.get("operation_kind")),
                        "counterparty": _counterparty_title(d["counterparty"]),
                        "payment_purpose": info.get("payment_purpose") or "",
                        "receipt": flt(d["receipt"], 2),
                        "payment": flt(d["payment"], 2),
                    }
                )
        if account_rows:
            data.append(
                {
                    "bank_account": account,
                    "indent": 0,
                    "is_group": 1,
                    "bold": 1,
                    "receipt": flt(total_receipt, 2),
                    "payment": flt(total_payment, 2),
                    "opening": account_rows[0]["opening"],
                    "closing": [r for r in account_rows if r.get("is_total")][-1]["closing"],
                }
            )
            data.extend(account_rows)
    return get_columns(filters), data


def execute(filters=None):
    from beeone_app.ledger.report import structure

    settings = structure.settings_of(REPORT)
    columns, data = report_rows(filters, settings)
    return structure.stack(columns, data, get_report_structure(filters), settings)


def _prepared(filters):
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = frappe._dict(filters or {})
    for key, value in get_default_filters().items():
        if filters.get(key) in (None, ""):
            filters[key] = value
    return validate_filters(filters)


def header_lines(filters):
    from frappe.utils import formatdate

    organization = frappe.db.get_value("Organization", filters.organization, "title") or filters.organization
    lines = [
        f"Період: {formatdate(filters.date_from, 'dd.mm.yyyy')} — {formatdate(filters.date_to, 'dd.mm.yyyy')}",
        f"Організація: {organization}",
        f"Напрям: {DIRECTION_LABELS[filters.direction]}",
    ]
    if filters.get("variant"):
        lines.append(f"Варіант: {filters.variant}")
    if filters.get("bank_account"):
        lines.append(f"Банківський рахунок: {filters.bank_account}")
    if filters.get("operation_kind"):
        lines.append(f"Вид операції: {frappe._(filters.operation_kind)}")
    return lines


@frappe.whitelist()
def get_header(filters=None):
    lines = header_lines(_prepared(filters))
    return {"title": TITLE, "lines": lines, "text": " · ".join(lines)}


def table_model(filters):
    filters = _prepared(filters)
    columns, data = report_rows(filters)
    columns = [c for c in columns if not c.get("hidden")]
    kinds = {"posting_date": "date", "receipt": "money", "payment": "money", "opening": "money", "closing": "money"}
    rows = [
        {
            "kind": "total" if row.get("is_total") else ("group" if row.get("is_group") else "item"),
            "level": row.get("indent") or 0,
            "bold": bool(row.get("bold")),
            "cells": dict(row),
            "format": {},
        }
        for row in data
    ]
    return {
        "title": TITLE,
        "lines": header_lines(filters),
        "columns": [{"key": c["fieldname"], "label": c["label"], "kind": kinds.get(c["fieldname"], "label")} for c in columns],
        "rows": rows,
        "message": None,
    }


@frappe.whitelist()
def export_file(filters=None, file_type="xlsx"):
    """Excel/PDF file of the report."""
    from frappe.beeone import report_export as export

    table = table_model(filters)
    content = export.to_pdf(table) if file_type == "pdf" else export.to_xlsx(table)
    frappe.response["filename"] = f"bank_journal.{'pdf' if file_type == 'pdf' else 'xlsx'}"
    frappe.response["filecontent"] = content
    frappe.response["type"] = "binary"
