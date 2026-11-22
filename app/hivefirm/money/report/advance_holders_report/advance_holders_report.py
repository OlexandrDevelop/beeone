# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""GRO-354: Advance Holders Report (1C: «Расчеты с подотчетниками»; HiveBooks ua_accountable_persons_report).

Source of truth: docs/гроші/звіт-підзвітні-особи.md. Reads the «Advance Holder Settlements» register
(amount_currency; + is the debt of the advance holder, − is an overspend). Rows: advance holder → currency →
settlement document (with `by_document`). Variants: «Розрахунки з підзвітними» (holder level) and
«Прострочені звіти» (holder → document, `days_overdue` > 0).
"""

from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import add_days, getdate, today

from hivefirm.money.report.loans_report.loans_report import _allowed_organizations

REGISTER = "Advance Holder Settlements"

MAIN_VARIANT = "Розрахунки з підзвітними"
OVERDUE_VARIANT = "Прострочені звіти"
VARIANTS = (MAIN_VARIANT, OVERDUE_VARIANT)

# The term to report after the issue, calendar days. The docs do not fix a settings field for it
# (PKU 170.9.2): taken from the site config `advance_report_days`, 5 by default.
DEFAULT_REPORT_DAYS = 5

MESSAGE_PERIOD_REQUIRED = "Вкажіть період звіту"
MESSAGE_PERIOD_ORDER = "Дата початку періоду пізніша за дату кінця"
MESSAGE_ORGANIZATION_REQUIRED = "Вкажіть організацію"
MESSAGE_ORGANIZATION = "Організація недоступна"
MESSAGE_VARIANT = "Невідомий варіант звіту: {0}"

MEASURES = ("opening", "issued", "reported", "returned", "closing")


def _d(value):
    return Decimal(str(value or 0))


def report_days():
    value = frappe.conf.get("advance_report_days")
    return int(value) if value not in (None, "") else DEFAULT_REPORT_DAYS


def get_default_filters():
    """Default parameters: the main organization, from the first of the month to today."""
    from hivefirm.company.settings import get_setting

    current = getdate(today())
    return {
        "organization": get_setting("default_organization") or None,
        "date_from": current.replace(day=1),
        "date_to": current,
        "by_document": 0,
    }


def validate_filters(filters):
    """Required parameters, period order, organization access, variant; applies the variant presets."""
    filters = frappe._dict(filters or {})
    if not filters.get("organization"):
        frappe.throw(_(MESSAGE_ORGANIZATION_REQUIRED))
    if not filters.get("date_from") or not filters.get("date_to"):
        frappe.throw(_(MESSAGE_PERIOD_REQUIRED))
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(MESSAGE_PERIOD_ORDER))
    allowed = _allowed_organizations()
    if allowed is not None and filters.organization not in allowed:
        frappe.throw(_(MESSAGE_ORGANIZATION))
    variant = filters.get("variant")
    if variant and variant not in VARIANTS:
        frappe.throw(_(MESSAGE_VARIANT).format(variant))
    if variant == OVERDUE_VARIANT:
        filters.by_document = 1
    return filters


def get_columns(filters=None):
    money = {"fieldtype": "Currency", "width": 130, "precision": 2}
    return [
        {"fieldname": "employee", "label": _("Advance Holder"), "fieldtype": "Link", "options": "Employee", "width": 220},
        {"fieldname": "currency", "label": _("Currency"), "fieldtype": "Link", "options": "Currency", "width": 80},
        {
            "fieldname": "settlement_document",
            "label": _("Settlement Document"),
            "fieldtype": "Dynamic Link",
            "options": "settlement_document_type",
            "width": 200,
        },
        {"fieldname": "opening", "label": _("Сальдо на початок"), **money},
        {"fieldname": "issued", "label": _("Видано"), **money},
        {"fieldname": "reported", "label": _("Витрачено за звітами"), **money},
        {"fieldname": "returned", "label": _("Повернено"), **money},
        {"fieldname": "closing", "label": _("Сальдо на кінець"), **money},
        {"fieldname": "days_overdue", "label": _("Днів без звіту"), "fieldtype": "Int", "width": 100},
    ]


def _register_rows(filters):
    reg_filters = [
        [REGISTER, "organization", "=", filters.organization],
        [REGISTER, "posting_date", "<=", getdate(filters.date_to)],
    ]
    for key in ("employee", "currency"):
        if filters.get(key):
            reg_filters.append([REGISTER, key, "=", filters[key]])
    frappe.has_permission(REGISTER, "read", throw=True)
    return frappe.get_list(
        REGISTER,
        filters=reg_filters,
        fields=[
            "employee",
            "currency",
            "settlement_document_type",
            "settlement_document",
            "direction",
            "registrar_type",
            "posting_date",
            "amount_currency",
        ],
        order_by="posting_date asc",
        limit_page_length=0,
    )


def _documents(filters):
    """Totals per (employee, currency, settlement document) with the issue date."""
    date_from, date_to = getdate(filters.date_from), getdate(filters.date_to)
    documents = {}
    for row in _register_rows(filters):
        key = (row.employee, row.currency, row.settlement_document_type, row.settlement_document)
        item = documents.setdefault(
            key,
            {
                "employee": row.employee,
                "currency": row.currency,
                "settlement_document_type": row.settlement_document_type,
                "settlement_document": row.settlement_document,
                "opening": Decimal(0),
                "issued": Decimal(0),
                "reported": Decimal(0),
                "returned": Decimal(0),
                "balance": Decimal(0),
                "issue_date": None,
            },
        )
        amount, posted = _d(row.amount_currency), getdate(row.posting_date)
        item["balance"] += amount
        if row.direction == "receipt" and (item["issue_date"] is None or posted < item["issue_date"]):
            item["issue_date"] = posted
        if posted < date_from:
            item["opening"] += amount
        elif row.direction == "receipt":
            item["issued"] += amount
        elif row.registrar_type == "Expense Report":
            item["reported"] += -amount
        else:
            item["returned"] += -amount
    term = report_days()
    for item in documents.values():
        item["closing"] = item["opening"] + item["issued"] - item["reported"] - item["returned"]
        overdue = 0
        if item["closing"] > 0 and item["issue_date"]:
            overdue = max(0, (date_to - getdate(add_days(item["issue_date"], term))).days)
        item["days_overdue"] = overdue
    return list(documents.values())


def _total(items, **extra):
    total = {m: sum((i[m] for i in items), Decimal(0)) for m in MEASURES}
    total["days_overdue"] = max((i["days_overdue"] for i in items), default=0)
    return {**total, **extra}


def _flt(row):
    for measure in MEASURES:
        row[measure] = float(row[measure])
    return row


def build_rows(filters):
    documents = _documents(filters)
    if filters.get("variant") == OVERDUE_VARIANT:
        documents = [d for d in documents if d["days_overdue"] > 0]
    documents = [d for d in documents if any(d[m] for m in MEASURES)]
    by_document = bool(int(filters.get("by_document") or 0))

    holders = {}
    for item in documents:
        holders.setdefault(item["employee"], []).append(item)

    rows = []
    for employee in sorted(holders):
        items = holders[employee]
        by_currency = {}
        for item in items:
            by_currency.setdefault(item["currency"], []).append(item)
        currencies = sorted(by_currency)
        # the holder total mixes currencies, so with several of them it is shown at the currency level only
        single = len(currencies) == 1
        head = {"employee": employee, "indent": 0, "row_key": {"employee": employee}}
        if single:
            rows.append(_flt(_total(items, currency=currencies[0], **head)))
        else:
            rows.append({**head, "currency": None, **{m: None for m in MEASURES}, "days_overdue": max(i["days_overdue"] for i in items)})
        if single and not by_document:
            continue
        for currency in currencies:
            group = by_currency[currency]
            if not single:
                rows.append(
                    _flt(_total(group, employee=employee, currency=currency, indent=1, row_key={"employee": employee, "currency": currency}))
                )
            if by_document:
                for item in sorted(group, key=lambda i: (i["issue_date"] or date_min(), i["settlement_document"] or "")):
                    rows.append(
                        _flt(
                            {
                                **item,
                                "indent": 2,
                                "row_key": {
                                    "employee": employee,
                                    "currency": currency,
                                    "settlement_document": item["settlement_document"],
                                },
                            }
                        )
                    )
    return rows


def date_min():
    return getdate("1900-01-01")


REPORT = "Advance Holders Report"


def get_report_structure(filters=None):
    """The tab «Структура»: advance holder → currency (→ settlement document with «by document»), as the rows are by
    default; the resources are the balance at the start over the one at the end and the movements of the period."""
    from hivefirm.ledger.report import structure

    default = ["employee", "currency"]
    if int((filters or {}).get("by_document") or 0):
        default.append("document")
    return structure.declare(
        [("employee", "Advance Holder"), ("currency", "Currency"), ("document", "Settlement Document")],
        default,
        [
            ("saldo", "Balance", (("opening", "Сальдо на початок"), ("closing", "Сальдо на кінець"))),
            ("movement", "Movement", (("issued", "Видано"), ("reported", "Витрачено за звітами"), ("returned", "Повернено"))),
        ],
    )


def _grouped(filters, chosen):
    """The settlement documents under the levels the user chose, with the totals of every group; the documents
    stay under the last level when it is chosen."""
    from hivefirm.finance.report import levels

    documents = _documents(filters)
    if filters.get("variant") == OVERDUE_VARIANT:
        documents = [d for d in documents if d["days_overdue"] > 0]
    documents = [
        _flt({**d, "row_key": {k: d[k] for k in ("employee", "currency", "settlement_document")}})
        for d in sorted(documents, key=lambda i: (i["issue_date"] or date_min(), i["settlement_document"] or ""))
        if any(d[m] for m in MEASURES)
    ]
    dimensions = {"employee": levels.link("employee", "Employee"), "currency": levels.by_field("currency")}
    return levels.group_rows(
        documents, chosen, dimensions, {**dict.fromkeys(MEASURES, "sum"), "days_overdue": "max"}, detail="document"
    )


def execute(filters=None):
    from hivefirm.finance.report import levels
    from hivefirm.ledger.report import structure

    filters = validate_filters(filters)
    declared, settings = get_report_structure(filters), structure.settings_of(REPORT)
    columns, rows = get_columns(filters), None
    chosen = levels.chosen(declared, settings)
    if chosen:
        rows = _grouped(filters, chosen)
    if rows is None:
        rows = build_rows(filters)
    else:
        columns = [levels.group_column(), *columns]
    return structure.stack(columns, rows, declared, settings)
