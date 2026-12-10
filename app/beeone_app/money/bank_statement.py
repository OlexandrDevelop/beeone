# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""«Банківська виписка»: the workplace of the bank statement (docs/гроші/банківська-виписка.md).

One account and one period: the lines of the statement and the bank documents entered without a statement, the
balances and turnovers of the account; loading a statement file (iBank2 / 1C, CSV, XLSX, XML: the format, the account
and the columns are found by the file) or the statement of a bank API (ПриватБанк, Монобанк); the recognition, the
manual allocation of a line (kind, counterparty, contract, cash flow item, the payment breakdown by documents), the
creation and the posting of «Надходження на рахунок» / «Витрата з рахунку», the link of a line with a document that
already exists (the documents loaded from 1C) and back.
The algorithms of the lines are those of the bank exchange (beeone_app.money.bank_exchange): import_pipeline,
recognize, create_documents, cancel_import.
"""

import json
import uuid

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, today

from beeone_app.money.bank_exchange import file_check as fc

LINE = "Bank Statement Line"
RECEIPT, PAYMENT = "Bank Receipt", "Bank Payment"
DOCTYPES = (RECEIPT, PAYMENT)
RULE = "Exchange Rule"
HANDLER = "bank_exchange"
API_FORMATS = ("privat24", "monobank")
FORMAT_LABELS = {
    "ibank2": "1С / iBank2 (TXT)",
    "generic": "Таблиця (CSV, XLSX, XML)",
    "privat24": "API ПриватБанку (Автоклієнт)",
    "monobank": "API Монобанку",
}
KIND_LABELS = {
    "customer_payment": "Оплата від покупця",
    "supplier_refund": "Повернення від постачальника",
    "from_acquirer": "Від еквайрера",
    "from_delivery_service": "Від служби доставки",
    "collection": "Інкасація",
    "loan_received": "Отримання кредиту / позики",
    "currency_sale": "Продаж валюти",
    "pfu_reimbursement": "Відшкодування від ПФУ",
    "supplier_payment": "Оплата постачальнику",
    "customer_refund": "Повернення покупцю",
    "tax_payment": "Сплата податків",
    "payroll": "Виплата зарплати",
    "cash_withdrawal": "Зняття готівки",
    "currency_exchange": "Купівля валюти",
    "loan_repayment": "Погашення кредиту / позики",
    "other_settlements": "Інші розрахунки з контрагентами",
}
OTHER_LABEL = {RECEIPT: "Інше надходження", PAYMENT: "Інше списання"}
# the kinds with the payment breakdown by contracts and settlement documents, and the side of the settlements
SETTLEMENT_SIDE = {
    "customer_payment": "customer",
    "customer_refund": "customer",
    "supplier_payment": "supplier",
    "supplier_refund": "supplier",
}
SETTLEMENTS = {"customer": "Customer Settlements", "supplier": "Supplier Settlements"}
CONTRACT_KIND = {"customer": "with_customer", "supplier": "with_supplier"}
MANUAL_PREFIX = "manual-"
LINE_FIELDS = (
    "name", "operation_date", "amount", "currency", "counterparty_iban", "counterparty_code", "counterparty_name",
    "bank_document_number", "payment_purpose", "external_id", "line_state", "counterparty", "contract",
    "suggested_kind", "suggested_document_type", "suggested_document", "allocation", "document_type", "document",
    "error_message",
)


# ---------------------------------------------------------------------------------------------------------- access


def _check_role():
    from beeone_app.money.doctype.bank_statement_line.bank_statement_line_commands import _check_role as check

    check()


def _account(bank_account):
    """The account of an organization the user may see, as a dict; PermissionError otherwise."""
    if not bank_account:
        frappe.throw(_("Виберіть банківський рахунок"))
    account = frappe.db.get_value(
        "Bank Account", bank_account, ["name", "owner", "owner_type", "iban", "currency", "title", "bank"], as_dict=True
    )
    if not account or account.owner_type != "organization":
        frappe.throw(_("Рахунок {0} не належить організації").format(bank_account))
    if not frappe.has_permission("Organization", "read", account.owner):
        frappe.throw(_("Немає доступу до організації {0}").format(account.owner), frappe.PermissionError)
    return account


def _names(names):
    if isinstance(names, str):
        names = json.loads(names) if names.strip().startswith("[") else [n for n in names.split(",") if n.strip()]
    return list(dict.fromkeys(n.strip() for n in names or [] if n and n.strip()))


def _can_post():
    from beeone_app.money.bank_exchange.create_documents import _check_can_post

    try:
        _check_can_post()
        return True
    except frappe.PermissionError:
        frappe.local.message_log = []
        return False


# ---------------------------------------------------------------------------------------------------------- context


@frappe.whitelist()
def context():
    """The organizations, their accounts (with the exchange settings) and the operation kinds of the workplace."""
    _check_role()
    from beeone_app.money.bank_exchange.settings import SECRET_REF, _options, find_rule

    organizations = frappe.get_list(
        "Organization", filters={"deletion_mark": 0}, fields=["name", "title"], order_by="title", limit_page_length=0
    )
    allowed = [o.name for o in organizations]
    accounts = frappe.get_all(
        "Bank Account",
        filters={"owner_type": "organization", "owner": ["in", allowed or [""]], "deletion_mark": 0},
        fields=["name", "title", "owner", "iban", "currency", "bank", "is_closed"],
        order_by="is_closed, title",
    )
    banks = {
        b.name: b.title
        for b in frappe.get_all("Bank", filters={"name": ["in", list({a.bank for a in accounts if a.bank}) or [""]]},
            fields=["name", "title"])
    }
    for account in accounts:
        account.bank_title = banks.get(account.bank) or ""
        rule = find_rule(account.name)
        options = _options(rule) if rule else {}
        account.statement_format = options.get("statement_format") or ""
        account.api = account.statement_format in API_FORMATS
        account.has_token = any(options.get(k) == SECRET_REF for k in ("access_token", "api_key"))
    return {
        "organizations": organizations,
        "accounts": accounts,
        "kinds": {"in": _kinds(RECEIPT), "out": _kinds(PAYMENT)},
        "settlement_kinds": SETTLEMENT_SIDE,
        "can_post": _can_post(),
        "can_create_counterparties": bool(frappe.has_permission("Counterparty", "create")),
        "formats": FORMAT_LABELS,
        "today": today(),
    }


def _kinds(doctype):
    from beeone_app.company.settings import is_enabled

    options = (frappe.get_meta(doctype).get_field("operation_kind").options or "").split("\n")
    hidden = {"from_acquirer": "use_acquiring", "from_delivery_service": "use_delivery", "currency_sale": "use_multi_currency", "currency_exchange": "use_multi_currency"}
    result = []
    for value in options:
        if not value or (value in hidden and not is_enabled(hidden[value])):
            continue
        result.append({"value": value, "label": _(OTHER_LABEL[doctype] if value == "other" else KIND_LABELS.get(value, value))})
    return result


def _kind_label(kind, amount):
    if not kind:
        return ""
    if kind == "other":
        return _(OTHER_LABEL[RECEIPT if flt(amount) > 0 else PAYMENT])
    return _(KIND_LABELS.get(kind, kind))


# ---------------------------------------------------------------------------------------------------------- statement


@frappe.whitelist()
def statement(bank_account, date_from, date_to):
    """The rows of the account in the period (the lines and the documents without a line) and the figures."""
    _check_role()
    account = _account(bank_account)
    start, end = getdate(date_from), getdate(date_to)
    if start > end:
        frappe.throw(_("Початок періоду пізніший за кінець"))

    lines = frappe.get_all(
        LINE,
        filters={"bank_account": bank_account, "operation_date": ["between", [start, end]], "deletion_mark": 0},
        fields=list(LINE_FIELDS),
        order_by="operation_date, name",
        limit_page_length=0,
    )
    documents = []
    for doctype in DOCTYPES:
        documents += [
            {**d, "doctype": doctype}
            for d in frappe.get_all(
                doctype,
                filters={
                    "bank_account": bank_account,
                    "posting_date": ["between", [start, end]],
                    "deletion_mark": 0,
                    "docstatus": ["!=", 2],
                },
                fields=["name", "posting_date", "document_amount", "counterparty", "operation_kind", "payment_purpose",
                    "docstatus", "bank_document_number", "statement_line"],
                limit_page_length=0,
            )
        ]
    # a document unposted to a draft keeps its `statement_line` while the line forgets it (GRO-149): the line shows it
    free = {l.name: l for l in lines if not l.document}
    for d in documents:
        line = free.pop(d.get("statement_line") or "", None)
        if line:
            line.document_type, line.document, line.line_state = d["doctype"], d["name"], "posted"
    linked = {(l.document_type, l.document) for l in lines if l.document}
    by_document = {(d["doctype"], d["name"]): d for d in documents}
    # the documents of the lines that lie outside the period
    for line in lines:
        key = (line.document_type, line.document)
        if line.document and key not in by_document and line.document_type in DOCTYPES:
            found = frappe.db.get_value(line.document_type, line.document, ["name", "docstatus", "operation_kind"], as_dict=True)
            if found:
                by_document[key] = {**found, "doctype": line.document_type}

    titles = _titles(lines, documents)
    rows = [_line_row(line, by_document, titles) for line in lines]
    rows += [_document_row(d, titles) for d in documents if (d["doctype"], d["name"]) not in linked]
    rows.sort(key=lambda r: (r["date"], 0 if r["amount"] > 0 else 1, r["name"]))
    return {"rows": rows, "figures": _figures(account, start, end, rows)}


def _titles(lines, documents):
    counterparties = {l.counterparty for l in lines if l.counterparty} | {d["counterparty"] for d in documents if d.get("counterparty")}
    contracts = {l.contract for l in lines if l.contract}
    for line in lines:
        for row in _allocation(line).get("rows") or []:
            if row.get("contract"):
                contracts.add(row["contract"])
    return {
        "counterparty": dict(
            frappe.get_all("Counterparty", filters={"name": ["in", list(counterparties) or [""]]},
                fields=["name", "counterparty_name"], as_list=True)
        ),
        "contract": dict(
            frappe.get_all("Counterparty Contract", filters={"name": ["in", list(contracts) or [""]]},
                fields=["name", "contract_name"], as_list=True)
        ),
    }


def _allocation(line):
    raw = line.get("allocation")
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _line_row(line, by_document, titles):
    allocation = _allocation(line)
    document = by_document.get((line.document_type, line.document)) if line.document else None
    kind = (document or {}).get("operation_kind") or allocation.get("operation_kind") or line.suggested_kind
    state = line.line_state
    if line.error_message and state != "posted":
        state = "error"
    elif state == "posted" and document:
        state = "posted" if document.get("docstatus") == 1 else "draft"
    return {
        "key": "L:" + line.name,
        "source": "line",
        "name": line.name,
        "date": str(line.operation_date),
        "amount": flt(line.amount, 2),
        "currency": line.currency,
        "party_name": line.counterparty_name or "",
        "party_code": line.counterparty_code or "",
        "party_iban": line.counterparty_iban or "",
        "number": line.bank_document_number or "",
        "purpose": line.payment_purpose or "",
        "state": state,
        "line_state": line.line_state,
        "counterparty": line.counterparty,
        "counterparty_title": titles["counterparty"].get(line.counterparty) or "",
        "contract": line.contract,
        "contract_title": titles["contract"].get(line.contract) or "",
        "kind": kind,
        "kind_label": _kind_label(kind, line.amount),
        "suggested_document_type": line.suggested_document_type,
        "suggested_document": line.suggested_document,
        "document_type": line.document_type,
        "document": line.document,
        "docstatus": (document or {}).get("docstatus"),
        "error": line.error_message or "",
        "allocation": allocation,
        "contract_titles": {k: titles["contract"].get(k) for k in
            {r.get("contract") for r in allocation.get("rows") or [] if r.get("contract")}},
        "manual": (line.external_id or "").startswith(MANUAL_PREFIX),
        "linked": bool(allocation.get("linked")),
    }


def _document_row(d, titles):
    sign = 1 if d["doctype"] == RECEIPT else -1
    amount = sign * flt(d["document_amount"], 2)
    return {
        "key": f"D:{d['doctype']}:{d['name']}",
        "source": "document",
        "name": d["name"],
        "date": str(d["posting_date"]),
        "amount": amount,
        "party_name": titles["counterparty"].get(d.get("counterparty")) or "",
        "party_code": "",
        "party_iban": "",
        "number": d.get("bank_document_number") or "",
        "purpose": d.get("payment_purpose") or "",
        "state": "posted" if d["docstatus"] == 1 else "draft",
        "counterparty": d.get("counterparty"),
        "counterparty_title": titles["counterparty"].get(d.get("counterparty")) or "",
        "kind": d.get("operation_kind"),
        "kind_label": _kind_label(d.get("operation_kind"), amount),
        "document_type": d["doctype"],
        "document": d["name"],
        "docstatus": d["docstatus"],
        "error": "",
        "allocation": {},
    }


def _figures(account, start, end, rows):
    from beeone_app.money import queries

    def balance(at):
        try:
            found = queries.cash_balance_at(account.owner, cash_account=account.name, at=at, cash_kind="bank")
        except Exception:
            frappe.local.message_log = []
            return None
        return round(sum(flt(r.get("amount_currency")) for r in found), 2)

    lines = [r for r in rows if r["source"] == "line"]
    statement_in = round(sum(r["amount"] for r in lines if r["amount"] > 0), 2)
    statement_out = round(-sum(r["amount"] for r in lines if r["amount"] < 0), 2)
    books_in = round(sum(r["amount"] for r in rows if r["amount"] > 0 and r.get("docstatus") == 1), 2)
    books_out = round(-sum(r["amount"] for r in rows if r["amount"] < 0 and r.get("docstatus") == 1), 2)
    counts = {}
    for row in rows:
        counts[row["state"]] = counts.get(row["state"], 0) + 1
    done = sum(1 for r in lines if r["state"] in ("posted", "skipped"))
    return {
        "opening": balance(add_days(start, -1)),
        "closing": balance(end),
        "statement_in": statement_in,
        "statement_out": statement_out,
        "books_in": books_in,
        "books_out": books_out,
        "lines": len(lines),
        "done": done,
        "counts": counts,
        "currency": account.currency,
    }


# ---------------------------------------------------------------------------------------------------------- the file


def _file(file_url):
    if not file_url:
        frappe.throw(_("Не вибрано файл виписки"))
    file_doc = frappe.get_doc("File", {"file_url": file_url})
    # the bytes as they are: the platform would decode a text file itself (Windows-1251 of 1C as Windows-1250)
    content = file_doc.get_content(encodings=[])
    if isinstance(content, str):
        content = content.encode("utf-8")
    fc.check_size(content)
    return file_doc.file_name or file_url, content


def _detect_format(name, content):
    suffix = str(name or "").rsplit(".", 1)[-1].lower() if "." in str(name or "") else ""
    from beeone_app.money.bank_exchange.parsers import ibank2

    head = content[:4096]
    try:
        text = fc.decode(head)
    except Exception:
        frappe.local.message_log = []
        text = ""
    if ibank2.HEADER in text:
        return "ibank2"
    if suffix in ("csv", "xlsx", "xml"):
        return "generic"
    if suffix == "xls":
        frappe.throw(_("Старий формат Excel (.xls) не читається: збережіть файл як .xlsx або вивантажте з банку CSV чи 1С (TXT)"))
    frappe.throw(_("Невідомий формат файлу: потрібен файл 1С / iBank2 (TXT), CSV, XLSX або XML"))


def _ibank2_iban(content):
    from beeone_app.money.bank_exchange.parsers import ibank2

    header, documents = ibank2._split(fc.decode(content))
    return fc.normalize_iban(ibank2._first(header, ibank2.ACCOUNT_TAGS)) or ibank2._common_account(documents)


def _organization_accounts(organization=None):
    filters = {"owner_type": "organization", "deletion_mark": 0}
    if organization:
        filters["owner"] = organization
    return frappe.get_all("Bank Account", filters=filters, fields=["name", "iban", "owner", "title"])


def _account_by_iban(iban, current):
    """The account of the IBAN of the file: the current one when it fits, else another account of the organizations."""
    iban = fc.normalize_iban(iban)
    if not iban or fc.normalize_iban(current.iban) == iban:
        return current.name
    for account in _organization_accounts():
        if fc.normalize_iban(account.iban) == iban and frappe.has_permission("Organization", "read", account.owner):
            return account.name
    frappe.throw(_("У файлі виписка рахунку {0}, а такого рахунку немає серед рахунків організацій").format(iban))


def _parse(fmt, name, content, account, mapping):
    """The `Statement` of the file for the account."""
    if fmt == "ibank2":
        from beeone_app.money.bank_exchange.parsers import ibank2

        return ibank2.parse_content(content, account.iban)
    from beeone_app.money.bank_exchange.parsers import generic

    statement = generic.parse_content(content, name, mapping, account.iban)
    fc.check_iban(statement.file_iban, account.iban)
    return statement


def _mapping(mapping):
    if isinstance(mapping, str):
        try:
            mapping = json.loads(mapping) if mapping.strip() else None
        except ValueError:
            mapping = None
    return {k: v for k, v in (mapping or {}).items() if v} or None


@frappe.whitelist()
def preview_file(bank_account, file_url, mapping=None):
    """What the file holds: the format, the account (found by the IBAN of the file), the period, the turnovers, the
    duplicates and the first rows; for a table the columns and their mapping (guessed or the one saved for the account)."""
    _check_role()
    from beeone_app.money.bank_exchange import columns as col
    from beeone_app.money.bank_exchange.parsers import generic
    from beeone_app.money.bank_exchange.settings import _options, find_rule

    current = _account(bank_account)
    name, content = _file(file_url)
    fmt = _detect_format(name, content)
    result = {"format": fmt, "format_label": FORMAT_LABELS[fmt], "file_name": name}
    mapping = _mapping(mapping)

    if fmt == "ibank2":
        account = _account(_account_by_iban(_ibank2_iban(content), current))
    else:
        records = generic.read_records(content, name)
        if not records:
            frappe.throw(fc.MESSAGE_EMPTY)
        headers = [h for h in records[0].keys() if str(h or "").strip()]
        if not mapping:
            rule = find_rule(current.name)
            saved = _options(rule).get("mapping") if rule else None
            saved = _mapping(saved)
            mapping = saved if saved and all(c in headers for c in saved) else col.guess_mapping(headers)
        result.update(
            headers=headers,
            mapping=mapping,
            fields=[{"value": f, "label": _(col.LABELS[f])} for f in col.ORDER],
            sample_records=[{h: _cell(r.get(h)) for h in headers} for r in records[:5]],
        )
        if not col.is_complete(mapping):
            result.update(needs_mapping=1, account=current.name)
            return result
        account = _account(_account_by_iban(generic.file_iban(records, generic._mapping(mapping)), current))

    statement = _parse(fmt, name, content, account, mapping)
    if not statement.rows:
        frappe.throw(fc.MESSAGE_EMPTY)
    existing = set(
        frappe.get_all(
            LINE,
            filters={"bank_account": account.name, "external_id": ["in", [r["external_id"] for r in statement.rows]]},
            pluck="external_id",
        )
    )
    preview = statement.preview()
    rows = [
        {
            "date": str(r["operation_date"]),
            "amount": r["amount"],
            "party_name": r.get("counterparty_name") or "",
            "party_code": r.get("counterparty_code") or "",
            "purpose": r.get("payment_purpose") or "",
            "number": r.get("bank_document_number") or "",
            "duplicate": r["external_id"] in existing,
            "future": getdate(r["operation_date"]) > getdate(today()),
        }
        for r in statement.rows
    ]
    result.update(
        account=account.name,
        account_title=account.title,
        account_changed=account.name != current.name,
        file_iban=statement.file_iban,
        rows=rows,
        count=len(rows),
        new_count=sum(1 for r in rows if not r["duplicate"]),
        duplicates=sum(1 for r in rows if r["duplicate"]),
        period_from=str(preview["period_from"]) if preview["period_from"] else None,
        period_to=str(preview["period_to"]) if preview["period_to"] else None,
        receipts=preview["receipts"],
        payments=preview["payments"],
        warnings=preview["warnings"],
        mapping=mapping if fmt == "generic" else None,
    )
    return result


def _cell(value):
    if value is None:
        return ""
    return str(value)[:80]


@frappe.whitelist()
def import_file(bank_account, file_url, mapping=None, create_documents=0, auto_post=0, create_counterparties=0):
    """Load the file into the lines of the account, recognize them, link the documents that already exist and, when
    asked, create (and post) the documents of the recognized lines. Returns the summary."""
    _check_role()
    account = _account(bank_account)
    name, content = _file(file_url)
    fmt = _detect_format(name, content)
    mapping = _mapping(mapping) if fmt == "generic" else None
    statement = _parse(fmt, name, content, account, mapping)
    rule = _ensure_rule(account, fmt, mapping)
    run = frappe._dict(name=None, bank_account=account.name, exchange_rule=rule, statement_file=file_url,
        auto_post=cint(auto_post), create_counterparties=cint(create_counterparties), matched_only=1)
    return _load(run, account, statement.rows, cint(create_documents))


def _load(run, account, rows, create):
    from beeone_app.money.bank_exchange import import_pipeline as pipeline

    result = {"loaded": 0, "skipped_duplicates": 0, "created_documents": 0, "errors": 0, "lines": []}
    problems = []
    previous = frappe.flags.get("bank_import")
    frappe.flags.bank_import = True
    try:
        pipeline._load(run, rows, account.currency, result, problems)
    finally:
        frappe.flags.bank_import = previous
    result["status"] = pipeline.status_of(result["loaded"], result["errors"])
    result["summary"] = pipeline.summary_text(**{k: result[k] for k in ("loaded", "skipped_duplicates", "created_documents", "errors")})
    details = {
        "summary": result["summary"],
        "loaded": result["loaded"],
        "skipped_duplicates": result["skipped_duplicates"],
        "created_documents": 0,
        "errors": problems,
    }
    result["log"] = pipeline._write_log(run, result, details)
    return _after_load(run, result, problems, create)


def _after_load(run, result, problems, create):
    from beeone_app.money.bank_exchange import import_pipeline as pipeline

    lines = result.pop("lines", [])
    pipeline.recognize_lines(run, lines)
    result["linked"] = link_existing_documents(lines)
    created = pipeline.create_documents(run, lines) if create else {}
    result["created_documents"] = created.get("created_documents", 0)
    result["errors"] += created.get("errors", 0)
    pipeline._update_log(result, created.get("error_rows", []))
    result["problems"] = problems + [{"row": r["line"], "message": r["message"]} for r in created.get("error_rows", [])]
    result["recognized"] = frappe.db.count(LINE, {"name": ["in", lines or [""]], "line_state": "matched"})
    return result


def _ensure_rule(account, fmt, mapping=None):
    """The exchange rule of the account: created on the first load; a file format replaces a file format (an API
    rule keeps its format), the columns of a table are remembered."""
    from beeone_app.money.bank_exchange.settings import _options, find_rule

    rule = find_rule(account.name)
    if not rule:
        options = {"bank_account": account.name, "statement_format": fmt}
        if mapping:
            options["mapping"] = mapping
        doc = frappe.get_doc(
            {
                "doctype": RULE,
                "rule_name": _rule_name(account),
                "handler": HANDLER,
                "direction": "Import",
                "enabled": 1,
                "schedule": "Manual",
                "options": json.dumps(options, ensure_ascii=False),
            }
        ).insert(ignore_permissions=True)
        return doc.name
    options = _options(rule)
    changed = False
    if fmt and fmt not in API_FORMATS and options.get("statement_format") not in API_FORMATS and options.get("statement_format") != fmt:
        options["statement_format"] = fmt
        changed = True
    if mapping and options.get("mapping") != mapping:
        options["mapping"] = mapping
        changed = True
    if changed:
        frappe.db.set_value(RULE, rule, "options", json.dumps(options, ensure_ascii=False))
    return rule


def _rule_name(account):
    base = f"Виписка {account.title or account.name}"[:120]
    name, index = base, 2
    while frappe.db.exists(RULE, {"rule_name": name}):
        name, index = f"{base} ({index})", index + 1
    return name


# ---------------------------------------------------------------------------------------------------------- the bank API


@frappe.whitelist()
def save_bank_settings(bank_account, statement_format, token=None):
    """The exchange of the account with the bank API (ПриватБанк Автоклієнт, Монобанк): the format and the token."""
    _check_role()
    from beeone_app.money.bank_exchange.settings import _options, find_rule, set_secret

    account = _account(bank_account)
    if statement_format not in FORMAT_LABELS:
        frappe.throw(_("Невідомий формат {0}").format(statement_format))
    rule = _ensure_rule(account, None)
    options = _options(rule)
    options["statement_format"] = statement_format
    frappe.db.set_value(RULE, rule, "options", json.dumps(options, ensure_ascii=False))
    if token:
        set_secret(rule, "access_token", token.strip())
    if statement_format in API_FORMATS and not (token or _options(rule).get("access_token")):
        frappe.throw(_("Вкажіть токен доступу до API банку"))
    return find_rule(account.name)


@frappe.whitelist()
def fetch_from_bank(bank_account, date_from, date_to, create_documents=0, auto_post=0, create_counterparties=0):
    """The statement of the period from the bank API of the account, loaded as a file is."""
    _check_role()
    from beeone_app.money.bank_exchange.handlers import get_parser
    from beeone_app.money.bank_exchange.settings import _options, find_rule

    account = _account(bank_account)
    rule = find_rule(account.name)
    fmt = _options(rule).get("statement_format") if rule else None
    if fmt not in API_FORMATS:
        frappe.throw(_("Для рахунку не налаштовано обмін з банком через API"))
    run = frappe.get_doc(
        {
            "doctype": "Bank Exchange Run",
            "mode": "import_statement",
            "organization": account.owner,
            "bank_account": account.name,
            "statement_format": fmt,
            "exchange_rule": rule,
            "period_from": date_from,
            "period_to": min(getdate(date_to), getdate(today())),
            "auto_post": cint(auto_post),
            "create_counterparties": cint(create_counterparties),
            "matched_only": 1,
        }
    )
    run.insert()
    rows = get_parser(fmt)(run) or []
    run_like = frappe._dict(name=run.name, bank_account=account.name, exchange_rule=rule, statement_file=None,
        auto_post=cint(auto_post), create_counterparties=cint(create_counterparties), matched_only=1)
    result = _load(run_like, account, rows, cint(create_documents))
    frappe.db.set_value("Bank Exchange Run", run.name, "exchange_log", result.get("log"), update_modified=False)
    return result


# ---------------------------------------------------------------------------------------------------------- existing documents


def link_existing_documents(lines):
    """A line of the statement that is already in the books (a document entered by hand or loaded from 1C, of the same
    account, date and amount, without a line) is linked with that document instead of a new one. Returns the count."""
    linked = 0
    for line in frappe.get_all(
        LINE,
        filters={"name": ["in", list(lines or []) or [""]], "line_state": ["in", ["new", "matched"]], "document": ["is", "not set"]},
        fields=["name", "bank_account", "operation_date", "amount", "bank_document_number", "counterparty"],
        order_by="operation_date, name",
    ):
        found = _same_documents(line)
        if len(found) > 1 and line.bank_document_number:
            by_number = [d for d in found if (d.bank_document_number or "").strip() == line.bank_document_number.strip()]
            found = by_number or found
        if len(found) != 1:
            continue
        _link(line.name, found[0].doctype, found[0].name, found[0].counterparty)
        linked += 1
    return linked


def _same_documents(line):
    doctype = RECEIPT if flt(line.amount) > 0 else PAYMENT
    rows = frappe.get_all(
        doctype,
        filters={
            "bank_account": line.bank_account,
            "posting_date": line.operation_date,
            "document_amount": abs(flt(line.amount, 2)),
            "statement_line": ["is", "not set"],
            "deletion_mark": 0,
            "docstatus": ["!=", 2],
        },
        fields=["name", "bank_document_number", "counterparty"],
        limit=5,
    )
    for row in rows:
        row.doctype = doctype
    return rows


def _link(line_name, doctype, name, counterparty=None):
    frappe.db.set_value(doctype, name, "statement_line", line_name, update_modified=False)
    values = {"document_type": doctype, "document": name, "line_state": "posted", "error_message": None,
        "allocation": json.dumps({"linked": 1})}
    current = frappe.db.get_value(LINE, line_name, "counterparty")
    if counterparty and not current:
        values["counterparty"] = counterparty
    frappe.db.set_value(LINE, line_name, values)


@frappe.whitelist()
def candidates(name):
    """The documents of the account a line may be linked with: the same direction, without a line, ±7 days, the same
    amount first."""
    _check_role()
    line = frappe.get_doc(LINE, name)
    line.check_permission("read")
    doctype = RECEIPT if flt(line.amount) > 0 else PAYMENT
    rows = frappe.get_all(
        doctype,
        filters={
            "bank_account": line.bank_account,
            "posting_date": ["between", [add_days(line.operation_date, -7), add_days(line.operation_date, 7)]],
            "statement_line": ["is", "not set"],
            "deletion_mark": 0,
            "docstatus": ["!=", 2],
        },
        fields=["name", "posting_date", "document_amount", "counterparty", "payment_purpose", "docstatus", "operation_kind"],
        limit_page_length=200,
    )
    amount = abs(flt(line.amount, 2))
    titles = dict(
        frappe.get_all("Counterparty", filters={"name": ["in", list({r.counterparty for r in rows if r.counterparty}) or [""]]},
            fields=["name", "counterparty_name"], as_list=True)
    )
    for row in rows:
        row.doctype = doctype
        row.posting_date = str(row.posting_date)
        row.counterparty_title = titles.get(row.counterparty) or ""
        row.same_amount = flt(row.document_amount, 2) == amount
        row.days = abs((getdate(row.posting_date) - getdate(line.operation_date)).days)
        row.kind_label = _kind_label(row.operation_kind, line.amount)
    rows.sort(key=lambda r: (not r.same_amount, r.days, r.name))
    return rows[:30]


@frappe.whitelist()
def link_document(name, doctype, document):
    """Link a line with a document that is already in the books."""
    _check_role()
    if doctype not in DOCTYPES:
        frappe.throw(_("Документ може бути лише надходженням або витратою з рахунку"))
    line = frappe.get_doc(LINE, name)
    line.check_permission("write")
    if line.document:
        frappe.throw(_("Рядок вже використано документом {0}").format(line.document))
    doc = frappe.get_doc(doctype, document)
    doc.check_permission("write")
    if doc.bank_account != line.bank_account:
        frappe.throw(_("Документ іншого рахунку"))
    if (flt(line.amount) > 0) != (doctype == RECEIPT):
        frappe.throw(_("Напрям документа не відповідає рядку виписки"))
    if doc.get("statement_line"):
        frappe.throw(_("Документ вже пов'язано з рядком {0}").format(doc.statement_line))
    _link(line.name, doctype, document, doc.get("counterparty"))
    return {"ok": 1}


# ---------------------------------------------------------------------------------------------------------- allocation


@frappe.whitelist()
def save_allocation(name, allocation):
    """The manual allocation of a line: the counterparty and the contract go to the line, the kind, the item, the
    header fields and the breakdown by contracts and documents to `allocation`; the line becomes `matched`."""
    _check_role()
    allocation = json.loads(allocation) if isinstance(allocation, str) else (allocation or {})
    line = frappe.get_doc(LINE, name)
    line.check_permission("write")
    if line.line_state == "posted":
        frappe.throw(_("Рядок вже використано документом {0}").format(line.document))

    amount = abs(flt(line.amount, 2))
    rows = []
    for row in allocation.get("rows") or []:
        value = flt(row.get("amount"), 2)
        if value <= 0:
            continue
        rows.append({k: row.get(k) or None for k in ("contract", "document_type", "document")} | {"amount": value})
    if rows and round(sum(r["amount"] for r in rows), 2) != amount:
        frappe.throw(_("Сума розшифровки {0} не дорівнює сумі рядка {1}").format(
            frappe.format_value(sum(r["amount"] for r in rows), {"fieldtype": "Currency"}),
            frappe.format_value(amount, {"fieldtype": "Currency"})))
    kind = allocation.get("operation_kind") or None
    if kind:
        doctype = RECEIPT if flt(line.amount) > 0 else PAYMENT
        if kind not in (frappe.get_meta(doctype).get_field("operation_kind").options or "").split("\n"):
            frappe.throw(_("Вид операції {0} не підходить для цього рядка").format(kind))

    line.counterparty = allocation.get("counterparty") or None
    contract = allocation.get("contract") or None
    if not contract and rows and len({r["contract"] for r in rows}) == 1:
        contract = rows[0]["contract"]
    line.contract = contract if line.counterparty else None
    line.save()
    stored = {k: allocation.get(k) for k in ("operation_kind", "cash_flow_item", "income_expense_item", "business_line",
        "cash_box", "loan", "comment") if allocation.get(k)}
    if rows:
        stored["rows"] = rows
    state = line.line_state
    if state != "skipped":
        state = "matched" if (line.counterparty or kind) else "new"
    frappe.db.set_value(LINE, name, {"allocation": json.dumps(stored, ensure_ascii=False) if stored else None,
        "line_state": state, "error_message": None})
    return {"ok": 1, "state": state}


@frappe.whitelist()
def settlement_documents(name, counterparty, kind=None, contract=None):
    """The open settlement documents of the counterparty for the breakdown: the debt by document (in the currency of
    the settlements), the contract, the date; the side by the kind of the operation."""
    _check_role()
    line = frappe.get_doc(LINE, name)
    line.check_permission("read")
    side = SETTLEMENT_SIDE.get(kind) or ("customer" if flt(line.amount) > 0 else "supplier")
    register = SETTLEMENTS[side]
    organization = frappe.db.get_value("Bank Account", line.bank_account, "owner")
    if not counterparty or not frappe.db.table_exists(register):
        return {"rows": [], "contracts": []}
    conditions = ["counterparty = %(counterparty)s", "organization = %(organization)s", "settlement_document is not null",
        "settlement_document != ''"]
    values = {"counterparty": counterparty, "organization": organization}
    if contract:
        conditions.append("contract = %(contract)s")
        values["contract"] = contract
    rows = frappe.db.sql(
        f"""select contract, settlement_document_type as document_type, settlement_document as document,
            min(posting_date) as date, sum(amount_currency) as balance
        from `tab{register}` where {" and ".join(conditions)}
        group by contract, settlement_document_type, settlement_document
        having sum(amount_currency) != 0
        order by min(posting_date), settlement_document limit 200""",
        values,
        as_dict=True,
    )
    contracts = frappe.get_all(
        "Counterparty Contract",
        filters={"counterparty": counterparty, "organization": organization, "deletion_mark": 0},
        fields=["name", "contract_name", "contract_kind"],
        order_by="contract_date desc",
        limit_page_length=100,
    )
    titles = {c.name: c.contract_name for c in contracts}
    for row in rows:
        row.date = str(row.date)
        row.balance = flt(row.balance, 2)
        row.type_label = _(row.document_type)
        row.contract_title = titles.get(row.contract) or row.contract
    # a contract settled «by contract» keeps its debt without a document: the payment repays it, it is no advance
    debts = frappe.db.sql(
        f"""select contract, sum(amount_currency) as balance from `tab{register}`
        where counterparty = %(counterparty)s and organization = %(organization)s
        and (settlement_document is null or settlement_document = '') and settlement_type = 'debt'
        group by contract having sum(amount_currency) != 0""",
        values,
        as_dict=True,
    ) if not contract else []
    for debt in debts:
        debt.balance = flt(debt.balance, 2)
        debt.contract_title = titles.get(debt.contract) or debt.contract
    preferred = CONTRACT_KIND[side]
    contracts.sort(key=lambda c: c.contract_kind != preferred)
    return {"rows": rows, "contracts": contracts, "side": side, "contract_debts": debts}


@frappe.whitelist()
def default_cash_flow_item(kind, direction):
    """The item the document gives to the kind: shown in the allocation before the document is created."""
    if direction == "in":
        from beeone_app.money.doctype.bank_receipt.bank_receipt_form import default_cash_flow_item as item
    else:
        from beeone_app.money.doctype.bank_payment.bank_payment_form import default_cash_flow_item as item
    found = item(kind)
    return {"name": found, "title": frappe.db.get_value("Cash Flow Item", found, "title") if found else None}


# ---------------------------------------------------------------------------------------------------------- the documents


@frappe.whitelist()
def create_documents(names, auto_post=0, create_counterparties=0):
    """«Створити документи» for the chosen lines (new and matched): the allocation, else the recognition."""
    _check_role()
    from beeone_app.money.bank_exchange.create_documents import create_documents as create

    names = _names(names)
    result = create(names, auto_post=cint(auto_post), create_counterparties=cint(create_counterparties), matched_only=0)
    return _summary(result["created_documents"], result["error_rows"], documents=result["documents"])


@frappe.whitelist()
def post_documents(names):
    """Post the draft documents of the chosen lines (and the chosen documents without a line: `D:<doctype>:<name>`)."""
    _check_role()
    from beeone_app.money.doctype.bank_statement_line.bank_statement_line_form import clear_error, set_error

    done, errors = 0, []
    for line, doc in _documents_of(_names(names)):
        if doc.docstatus == 1:
            continue
        point = "bank_statement_post"
        frappe.db.savepoint(point)
        try:
            doc.submit()
            if line:
                clear_error(line)
            done += 1
        except Exception as e:
            frappe.db.rollback(save_point=point)
            frappe.local.message_log = []
            message = _clean(e)
            if line:
                set_error(line, message)
            errors.append({"line": line or doc.name, "message": message})
    return _summary(done, errors)


@frappe.whitelist()
def unpost_documents(names):
    """Cancel the posting of the documents of the chosen lines: the documents return to drafts."""
    _check_role()
    done, errors = 0, []
    for line, doc in _documents_of(_names(names)):
        if doc.docstatus != 1:
            continue
        point = "bank_statement_unpost"
        frappe.db.savepoint(point)
        try:
            doc.cancel()
            if line:
                # the document is a draft again, still of the line
                frappe.db.set_value(LINE, line, {"document_type": doc.doctype, "document": doc.name, "line_state": "posted"})
            done += 1
        except Exception as e:
            frappe.db.rollback(save_point=point)
            frappe.local.message_log = []
            errors.append({"line": line or doc.name, "message": _clean(e)})
    return _summary(done, errors)


@frappe.whitelist()
def unlink_documents(names):
    """«Відв'язати»: a document created from the line is deleted (a draft only), a document that was in the books is
    only unlinked; the line is free again."""
    _check_role()
    done, errors = 0, []
    for line, doc in _documents_of(_names(names)):
        if not line:
            continue
        point = "bank_statement_unlink"
        frappe.db.savepoint(point)
        try:
            linked = _allocation(frappe.db.get_value(LINE, line, ["allocation"], as_dict=True)).get("linked")
            if not linked and doc.docstatus == 1:
                frappe.throw(_("Документ {0} проведено: спочатку скасуйте проведення").format(doc.name))
            counterparty = frappe.db.get_value(LINE, line, "counterparty")
            frappe.db.set_value(LINE, line, {"document_type": None, "document": None, "error_message": None,
                "line_state": "matched" if counterparty else "new", **({"allocation": None} if linked else {})})
            if linked:
                frappe.db.set_value(doc.doctype, doc.name, "statement_line", None, update_modified=False)
            else:
                frappe.db.set_value(doc.doctype, doc.name, "statement_line", None, update_modified=False)
                frappe.delete_doc(doc.doctype, doc.name)
            done += 1
        except Exception as e:
            frappe.db.rollback(save_point=point)
            frappe.local.message_log = []
            errors.append({"line": line, "message": _clean(e)})
    return _summary(done, errors)


def _documents_of(keys):
    """(line or None, document) of the chosen rows: a line name or `D:<doctype>:<name>`."""
    result = []
    for key in keys:
        if key.startswith("D:"):
            _, doctype, name = key.split(":", 2)
            if doctype in DOCTYPES and frappe.db.exists(doctype, name):
                result.append((None, frappe.get_doc(doctype, name)))
            continue
        name = key[2:] if key.startswith("L:") else key
        values = frappe.db.get_value(LINE, name, ["document_type", "document"], as_dict=True)
        if values and values.document and values.document_type in DOCTYPES and frappe.db.exists(values.document_type, values.document):
            result.append((name, frappe.get_doc(values.document_type, values.document)))
            continue
        for doctype in DOCTYPES:
            # a draft that still holds the line after an unposting
            found = frappe.db.get_value(doctype, {"statement_line": name, "docstatus": 0}, "name") if values else None
            if found:
                result.append((name, frappe.get_doc(doctype, found)))
                break
    return result


def _summary(done, error_rows, **details):
    return {"processed": done, "errors": len(error_rows), "error_rows": error_rows, **details}


def _clean(error):
    from frappe.utils import strip_html

    return strip_html(str(error)).strip() or error.__class__.__name__


# ---------------------------------------------------------------------------------------------------------- the lines


@frappe.whitelist()
def recognize(names):
    _check_role()
    from beeone_app.money.doctype.bank_statement_line.bank_statement_line_commands import recognize as run

    names = [n[2:] if n.startswith("L:") else n for n in _names(names)]
    result = run(names)
    result["linked"] = link_existing_documents(names)
    return result


@frappe.whitelist()
def add_line(bank_account, operation_date, amount, counterparty_name=None, counterparty_code=None,
        counterparty_iban=None, bank_document_number=None, payment_purpose=None, counterparty=None):
    """A line entered by hand (a statement on paper, a single operation): then allocated as a loaded one."""
    _check_role()
    account = _account(bank_account)
    if counterparty and not counterparty_name:
        counterparty_name = frappe.db.get_value("Counterparty", counterparty, "counterparty_name")
    row = {
        "operation_date": getdate(operation_date),
        "amount": flt(amount, 2),
        "counterparty_name": (counterparty_name or "").strip(),
        "counterparty_code": (counterparty_code or "").strip(),
        "counterparty_iban": fc.normalize_iban(counterparty_iban),
        "bank_document_number": (bank_document_number or "").strip(),
        "payment_purpose": (payment_purpose or "").strip(),
        "external_id": MANUAL_PREFIX + uuid.uuid4().hex[:16],
    }
    from beeone_app.money.bank_exchange import import_pipeline as pipeline

    run = frappe._dict(name=None, bank_account=account.name)
    previous = frappe.flags.get("bank_import")
    frappe.flags.bank_import = True
    try:
        doc = pipeline._new_line(run, row, row["external_id"], account.currency)
        if counterparty:
            doc.counterparty = counterparty
        doc.insert(ignore_permissions=True)
    finally:
        frappe.flags.bank_import = previous
    if not counterparty:
        from beeone_app.money.bank_exchange.recognize import recognize_lines

        recognize_lines(names=[doc.name])
    else:
        frappe.db.set_value(LINE, doc.name, "line_state", "matched")
    return doc.name


@frappe.whitelist()
def skip(names):
    _check_role()
    from beeone_app.money.doctype.bank_statement_line.bank_statement_line_commands import skip as run

    return run([n[2:] if n.startswith("L:") else n for n in _names(names)])


@frappe.whitelist()
def return_lines(names):
    _check_role()
    from beeone_app.money.doctype.bank_statement_line.bank_statement_line_commands import return_lines as run

    return run([n[2:] if n.startswith("L:") else n for n in _names(names)])


@frappe.whitelist()
def delete_lines(names):
    """Delete the chosen lines that have no document (a wrong file, a line entered by mistake)."""
    _check_role()
    from beeone_app.money.doctype.bank_statement_line.bank_statement_line_commands import cancel_import_lines as run

    return run([n[2:] if n.startswith("L:") else n for n in _names(names)])
