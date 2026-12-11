# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""GRO-350: report structure of the «Cash Book» (Касова книга): parameters, defaults, checks and access.

Source of truth: docs/гроші/звіт-касова-книга.md. The sheets, columns and variants (GRO-351) are below, the print form is GRO-352.
"""

import json
import re

import frappe
from frappe import _
from frappe.utils import flt, formatdate, getdate, today

ROLES = ("Касир", "Бухгалтер", "Адміністратор")
PART_CASHIER = "Звіт касира"
PART_INSERT = "Вкладний аркуш"
PART_BOTH = "Обидва"
PARTS = (PART_CASHIER, PART_INSERT, PART_BOTH)

NO_ACCESS = "Немає доступу до звіту «Касова книга»"
PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
PARAMETER_REQUIRED = "Вкажіть параметр «{0}»"
ORGANIZATION_NOT_ALLOWED = "Організація {0} недоступна"
CASH_BOX_NOT_ALLOWED = "Каса {0} не належить організації {1}"
CURRENCY_NOT_ALLOWED = "Валюта {0} не є валютою каси {1}"
FIRST_SHEET_POSITIVE = "Перший номер аркуша має бути не менше 1"
INVALID_PART = "Невідомий вид частини звіту: {0}"

REQUIRED = {
    "organization": "Організація",
    "cash_box": "Каса",
    "currency": "Валюта",
    "date_from": "Період з",
    "date_to": "Період по",
    "first_sheet": "Перший номер аркуша",
    "part": "Вкладний аркуш / звіт касира",
}


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _main_organization():
    from beeone_app.company.settings import get_setting

    return _user_default("organization") or get_setting("default_organization")


def _allowed_organizations():
    """Organizations the session user may use (User Permission); None when not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    return [entry.get("doc") for entry in entries] if entries else None


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


def cash_box_choices(organization):
    """Cash boxes of the organization (boxes marked for deletion are not offered)."""
    if not organization:
        return []
    return frappe.get_all(
        "Cash Box", filters={"organization": organization, "deletion_mark": 0}, pluck="name", order_by="name"
    )


def currency_choices(cash_box):
    """Currencies of the cash box: a box keeps its own single currency."""
    currency = frappe.db.get_value("Cash Box", cash_box, "currency") if cash_box else None
    return [currency] if currency else []


def main_cash_box(organization):
    if not organization:
        return None
    box = frappe.db.get_value("Organization", organization, "main_cash_box")
    if box and box in cash_box_choices(organization):
        return box
    return None


def last_printed_sheet(organization, cash_box, currency, year):
    """Number of the last printed sheet of the year; 0 when nothing is printed.

    The printing (GRO-352) records the printed sheets in `Cash Book Sheet Log` (organization, cash_box,
    currency, year, sheet); until that doctype exists nothing is considered printed.
    """
    if not frappe.db.exists("DocType", "Cash Book Sheet Log"):
        return 0
    rows = frappe.get_all(
        "Cash Book Sheet Log",
        filters={"organization": organization, "cash_box": cash_box, "currency": currency, "year": year},
        fields=[{"MAX": "sheet", "as": "last"}],
        order_by="",
    )
    return int(rows[0].last or 0) if rows else 0


def default_first_sheet(date_from, organization=None, cash_box=None, currency=None):
    """The sheet after the last printed one of the year of `date_from`; from 1 January — 1."""
    day = getdate(date_from)
    if (day.month, day.day) == (1, 1):
        return 1
    return last_printed_sheet(organization, cash_box, currency, day.year) + 1


def defaults(on_date=None):
    """Default parameter values (the current date when omitted)."""
    day = getdate(on_date or today())
    organization = _main_organization()
    cash_box = main_cash_box(organization)
    currency = currency_choices(cash_box)[0] if cash_box else None
    return {
        "organization": organization,
        "cash_box": cash_box,
        "currency": currency,
        "date_from": day,
        "date_to": day,
        "first_sheet": default_first_sheet(day, organization, cash_box, currency),
        "part": PART_BOTH,
    }


@frappe.whitelist()
def get_cash_box_choices(organization=None, txt=""):
    check_access()
    return [{"value": name, "description": ""} for name in cash_box_choices(organization) if txt.lower() in name.lower()]


def _normalize(filters):
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = frappe._dict(filters or {})
    for key, value in defaults().items():
        if filters.get(key) in (None, ""):
            filters[key] = value
    return filters


def validate_filters(filters):
    for key, label in REQUIRED.items():
        if filters.get(key) in (None, ""):
            frappe.throw(_(PARAMETER_REQUIRED).format(_(label)))
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))
    if int(filters.first_sheet) < 1:
        frappe.throw(_(FIRST_SHEET_POSITIVE))
    if filters.part not in PARTS:
        frappe.throw(_(INVALID_PART).format(filters.part))
    allowed = _allowed_organizations()
    if allowed is not None and filters.organization not in allowed:
        frappe.throw(_(ORGANIZATION_NOT_ALLOWED).format(filters.organization))
    if filters.cash_box not in cash_box_choices(filters.organization):
        frappe.throw(_(CASH_BOX_NOT_ALLOWED).format(filters.cash_box, filters.organization))
    if filters.currency not in currency_choices(filters.cash_box):
        frappe.throw(_(CURRENCY_NOT_ALLOWED).format(filters.currency, filters.cash_box))


VARIANT_BOOK = "Касова книга (КО-4)"
VARIANT_TOTALS = "Підсумки за днями"
VARIANTS = (VARIANT_BOOK, VARIANT_TOTALS)
INVALID_VARIANT = "Невідомий варіант звіту: {0}"
DAY_LABEL = "Аркуш {0} · Каса за {1}"
RECEIPT, PAYMENT = "Cash Receipt", "Cash Payment"


def _register_filters(filters):
    return [
        ["organization", "=", filters.organization],
        ["cash_kind", "=", "cash"],
        ["cash_account", "=", filters.cash_box],
        ["currency", "=", filters.currency],
    ]


def _opening_balance(filters):
    """`amount_currency` of the register before the first day (an expense is stored negative)."""
    rows = frappe.get_list(
        "Cash Balance",
        filters=_register_filters(filters) + [["posting_date", "<", getdate(filters.date_from)]],
        fields=[{"SUM": "amount_currency", "as": "total"}],
        order_by="total",  # the default sort by the posting date is not allowed with an aggregate on PostgreSQL
        limit_page_length=0,
    )
    return flt(rows[0].total, 2) if rows else 0.0


def _movements(filters):
    """Register rows of the period summed by day and document: [{date, doctype, document, receipt, payment}]."""
    rows = frappe.get_list(
        "Cash Balance",
        filters=_register_filters(filters)
        + [["posting_date", "between", [getdate(filters.date_from), getdate(filters.date_to)]]],
        fields=["posting_date", "registrar_type", "registrar", "direction", {"SUM": "amount_currency", "as": "total"}],
        group_by="posting_date, registrar_type, registrar, direction",
        limit_page_length=0,
    )
    result = {}
    for row in rows:
        item = result.setdefault(
            (getdate(row.posting_date), row.registrar_type, row.registrar),
            {"date": getdate(row.posting_date), "doctype": row.registrar_type, "document": row.registrar,
             "receipt": 0.0, "payment": 0.0},
        )
        amount = abs(flt(row.total))
        item["receipt" if row.direction == "receipt" else "payment"] += amount
    return list(result.values())


def _number_key(name):
    """Natural order of document numbers: «ПКО-000003» before «ПКО-000005», before «ПКО-000010»."""
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", str(name or ""))]


def _parties(items):
    """{document: party}: counterparty, employee or the free text of the order."""
    result = {}
    for doctype, text_field in ((RECEIPT, "accepted_from"), (PAYMENT, "issued_to")):
        names = [i["document"] for i in items if i["doctype"] == doctype]
        if not names:
            continue
        for doc in frappe.get_all(
            doctype, filters={"name": ["in", names]},
            fields=["name", "counterparty", "advance_holder", text_field + " as text"],
        ):
            party = None
            if doc.advance_holder:
                party = frappe.db.get_value("Employee", doc.advance_holder, "title") or doc.advance_holder
            elif doc.counterparty:
                party = (
                    frappe.db.get_value("Counterparty", doc.counterparty, "counterparty_name") or doc.counterparty
                )
            result[doc.name] = party or doc.text or ""
    return result


def _corr_accounts(filters, items):
    """{document: corr accounts}: the opposite side of the cash account posting; empty without the ledger."""
    from beeone_app.ledger.policy import ledger_enabled_on

    result = {}
    for item in items:
        day = item["date"]
        if item["doctype"] not in (RECEIPT, PAYMENT) or not ledger_enabled_on(filters.organization, day):
            continue
        rows = frappe.get_all(
            "Ledger Entry",
            filters={"registrar_type": item["doctype"], "registrar": item["document"]},
            fields=["account_dr", "account_cr"],
            order_by="line_no",
        )
        side = "account_cr" if item["doctype"] == RECEIPT else "account_dr"
        accounts = []
        for row in rows:
            account = row.get(side)
            if account and account not in accounts:
                accounts.append(account)
        result[item["document"]] = ", ".join(accounts)
    return result


def _apply_variant(filters):
    variant = filters.get("variant") or VARIANT_BOOK
    if variant not in VARIANTS:
        frappe.throw(_(INVALID_VARIANT).format(variant))
    filters.variant = variant
    return filters


def build_days(filters):
    """Sheets of the book: [{sheet, date, opening, receipt, payment, closing, documents: [...]}] for the days with
    operations only; the sheet numbers run on from `first_sheet`; each day opens with the closing of the previous."""
    items = _movements(filters)
    parties = _parties(items)
    corr = _corr_accounts(filters, items)
    by_day = {}
    for item in items:
        by_day.setdefault(item["date"], []).append(item)
    balance = _opening_balance(filters)
    sheet = int(filters.first_sheet)
    days = []
    for day in sorted(by_day):
        documents = sorted(by_day[day], key=lambda i: (_number_key(i["document"]), i["doctype"] or ""))
        receipt = flt(sum(d["receipt"] for d in documents), 2)
        payment = flt(sum(d["payment"] for d in documents), 2)
        days.append(
            {
                "sheet": sheet,
                "date": day,
                "opening": flt(balance, 2),
                "receipt": receipt,
                "payment": payment,
                "closing": flt(balance + receipt - payment, 2),
                "documents": [
                    {
                        "document_type": d["doctype"],
                        "document": d["document"],
                        "party": parties.get(d["document"], ""),
                        "corr_account": corr.get(d["document"], ""),
                        "receipt": flt(d["receipt"], 2) or None,
                        "payment": flt(d["payment"], 2) or None,
                    }
                    for d in documents
                ],
            }
        )
        balance = balance + receipt - payment
        sheet += 1
    return days


REPORT = "Cash Book"


def get_report_structure(filters=None):
    """The tab «Структура» of the fixed form КО-4: the sheets of the days with their documents are the blank, so the
    only level is the sheet (the order of the rows never changes); the resources are the receipt over the payment
    and the balance at the start of the day over the one at its end. The printed sheets are not changed."""
    from beeone_app.ledger.report import structure

    return structure.declare(
        [("sheet", "Sheet")],
        ["sheet"],
        [
            ("turnover", "Turnover", (("receipt", "Receipt"), ("payment", "Payment"))),
            ("balance", "Balance", (("opening", "Opening Balance of the Day"), ("closing", "Closing Balance of the Day"))),
        ],
        1,
    )


def execute(filters=None):
    from beeone_app.ledger.report import structure

    columns_, data, message = _rows(filters)
    columns_, data = structure.stacked(REPORT, columns_, data, get_report_structure(filters))
    return columns_, data, message


def _rows(filters):
    check_access()
    filters = _apply_variant(_normalize(filters))
    validate_filters(filters)
    data = []
    for day in build_days(filters):
        data.append(
            {
                "document": _(DAY_LABEL).format(day["sheet"], formatdate(day["date"], "dd.mm.yyyy")),
                "sheet": day["sheet"],
                "date": day["date"],
                "opening": day["opening"],
                "receipt": day["receipt"],
                "payment": day["payment"],
                "closing": day["closing"],
                "indent": 0,
                "is_group": 1,
                "bold": 1,
                "red": ["closing"] if day["closing"] < 0 else [],
            }
        )
        if filters.variant == VARIANT_BOOK:
            for doc in day["documents"]:
                data.append({**doc, "date": day["date"], "indent": 1})
    return columns(filters), data, None


def _payroll_by_day(filters):
    """{date: amount} of the cash payments of the kind «payroll» (the «у тому числі на заробітну плату» row)."""
    rows = frappe.get_all(
        "Cash Payment",
        filters={"name": ["in", [d["document"] for d in _movements(filters) if d["doctype"] == PAYMENT] or [""]],
                 "operation_kind": "payroll"},
        pluck="name",
    )
    payroll = set(rows)
    result = {}
    for item in _movements(filters):
        if item["doctype"] == PAYMENT and item["document"] in payroll:
            result[item["date"]] = flt(result.get(item["date"], 0) + item["payment"], 2)
    return result


def print_context(filters):
    """Context of the КО-4 print form: the sheets by days, the parts to print and the year-end sheet count."""
    filters = _apply_variant(_normalize(filters))
    validate_filters(filters)
    payroll = _payroll_by_day(filters)
    days = build_days(filters)
    for day in days:
        day["date_text"] = formatdate(day["date"], "dd.mm.yyyy")
        day["payroll"] = payroll.get(day["date"], 0.0)
        day["carry_over"] = False
    date_to = getdate(filters.date_to)
    year_end = getdate(filters.date_from) <= getdate(f"{date_to.year}-12-31") <= date_to
    parts = [PART_CASHIER, PART_INSERT] if filters.part == PART_BOTH else [filters.part]
    return {
        "sheets": days,
        "parts": parts,
        "org": frappe.db.get_value("Organization", filters.organization, "full_name") or filters.organization,
        "cash_box": filters.cash_box,
        "currency": filters.currency,
        "year_total": days[-1]["sheet"] if year_end and days else 0,
    }


def print_html(filters):
    import os

    path = os.path.join(os.path.dirname(__file__), "cash_book_print.html")
    with open(path, encoding="utf-8") as handle:
        template = handle.read()
    return frappe.render_template(template, print_context(filters))


@frappe.whitelist()
def get_print_html(filters=None):
    check_access()
    return print_html(filters)


@frappe.whitelist()
def get_pdf(filters=None):
    """PDF of the printed sheets."""
    check_access()
    from frappe.utils.pdf import get_pdf as render_pdf

    frappe.local.response.filename = "cash_book.pdf"
    frappe.local.response.filecontent = render_pdf(print_html(filters))
    frappe.local.response.type = "pdf"


def columns(filters=None):
    money = {"fieldtype": "Currency", "precision": 2, "width": 130}
    return [
        {"fieldname": "document", "label": _("Document Number"), "fieldtype": "Dynamic Link",
         "options": "document_type", "width": 260},
        {"fieldname": "document_type", "label": _("Document Type"), "fieldtype": "Data", "hidden": 1, "width": 0},
        {"fieldname": "sheet", "label": _("Sheet"), "fieldtype": "Int", "width": 70},
        {"fieldname": "date", "label": _("Date"), "fieldtype": "Date", "width": 100},
        {"fieldname": "party", "label": _("Received From or Issued To"), "fieldtype": "Data", "width": 220},
        {"fieldname": "corr_account", "label": _("Corresponding Account"), "fieldtype": "Data", "width": 120},
        {"fieldname": "receipt", "label": _("Receipt"), **money},
        {"fieldname": "payment", "label": _("Payment"), **money},
        {"fieldname": "opening", "label": _("Opening Balance of the Day"), **money},
        {"fieldname": "closing", "label": _("Closing Balance of the Day"), **money},
    ]
