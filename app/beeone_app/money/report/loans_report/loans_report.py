"""GRO-347 report structure, GRO-348 rows and columns: Loans Report (1C: ОСВ по рахунках 50, 60, 684; ua_accounting ua_loans_report).

Source of truth: docs/гроші/звіт-кредити-і-позики.md, "Параметри і відбори". This module holds the
filter contract, the defaults and the server checks; the rows, columns and UAH group totals (GRO-348) are below; variants, drill-down and
layout belong to the next tasks.
"""

import json

import frappe
from frappe import _
from frappe.utils import add_days, flt, formatdate, getdate, today

from beeone_app.money.loans import interest_balance, principal_balance

LOAN_KINDS = ("bank_credit", "loan", "repayable_aid")

MESSAGE_PERIOD_REQUIRED = "Вкажіть період звіту"
MESSAGE_PERIOD_ORDER = "Дата початку періоду пізніша за дату кінця"
MESSAGE_ORGANIZATION_REQUIRED = "Вкажіть організацію"
MESSAGE_ORGANIZATION = "Організація недоступна"
MESSAGE_LOAN_KIND = "Невірний вид кредиту"


def get_default_filters():
    """Default parameters: the main organization, the current year to date, open loans only."""
    from beeone_app.company.settings import get_setting

    current = getdate(today())
    return {
        "organization": get_setting("default_organization") or None,
        "date_from": current.replace(month=1, day=1),
        "date_to": current,
        "open_only": 1,
    }


def _allowed_organizations():
    """The organizations the session user may use (User Permission); None when not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    if not entries:
        return None
    return [entry.get("doc") for entry in entries]


def validate_filters(filters):
    """Server check of the parameters: required ones, period order, loan kind, organization access, loan choice."""
    from beeone_app.money.report.loans_report.loans_report_form import validate_loan

    filters = frappe._dict(filters or {})
    if not filters.get("organization"):
        frappe.throw(MESSAGE_ORGANIZATION_REQUIRED)
    if not filters.get("date_from") or not filters.get("date_to"):
        frappe.throw(MESSAGE_PERIOD_REQUIRED)
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(MESSAGE_PERIOD_ORDER)
    if filters.get("loan_kind") and filters.loan_kind not in LOAN_KINDS:
        frappe.throw(MESSAGE_LOAN_KIND)
    allowed = _allowed_organizations()
    if allowed is not None and filters.organization not in allowed:
        frappe.throw(MESSAGE_ORGANIZATION)
    validate_loan(filters)
    return filters


MONEY_COLUMNS = (
    ("principal_opening", "Тіло на початок"),
    ("received", "Отримано"),
    ("repaid", "Погашено тіла"),
    ("principal_closing", "Тіло на кінець"),
    ("interest_accrued", "Нараховано відсотків"),
    ("interest_paid", "Сплачено відсотків"),
    ("interest_due", "Борг за відсотками"),
)


# --- GRO-349: variants, drill-down, formatting, header, export ----------------------------------------------

REPORT = "Loans Report"
TITLE = "Кредити і позики"

MAIN = "Кредити і позики"
BY_TERM = "Короткострокові / довгострокові"
INTEREST = "Відсотки за період"
VARIANTS = (MAIN, BY_TERM, INTEREST)

# grouping of the rows and the `open_only` the variant presets (docs "Варіанти звіту")
GROUPING = {MAIN: "lender", BY_TERM: "term", INTEREST: None}
OPEN_ONLY = {MAIN: 1, BY_TERM: 0, INTEREST: 0}
INTEREST_COLUMNS = ("interest_accrued", "interest_paid", "interest_due")
TERM_ORDER = ("short_term", "long_term")
TERM_LABELS = {"short_term": "Короткостроковий", "long_term": "Довгостроковий"}
OVERDUE = "overdue"
NEGATIVE = "negative"
ROLES = ("Бухгалтер-обліковець", "Керівник")


def _loads(value):
    return json.loads(value) if isinstance(value, str) else value


def _check_access():
    if frappe.session.user == "Administrator":
        return
    if not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_("Not permitted"), frappe.PermissionError)


def list_variants():
    """Names of the predefined variants."""
    return list(VARIANTS)


def apply_variant(filters):
    """Preset `open_only` of `filters` by the chosen variant when the parameter is not given (the form sets it
    on choosing a variant, the user may change it after); no variant = the main one."""
    variant = filters.get("variant")
    if variant and variant not in VARIANTS:
        frappe.throw(_("Невідомий варіант звіту: {0}").format(variant))
    if variant and filters.get("open_only") in (None, ""):
        filters["open_only"] = OPEN_ONLY[variant]
    return filters


def save_variant(title, settings, user=None, is_default=False, is_shared=False):
    """Save a user variant via the platform `report_variants`; the predefined ones never change."""
    from frappe.beeone import report_variants

    return report_variants.save_variant(REPORT, title, settings, user=user, is_default=is_default, is_shared=is_shared)


def get_variant(title=None, name=None, user=None):
    from frappe.beeone import report_variants

    return report_variants.get_variant(REPORT, title=title, name=name, user=user)


def _money_columns(filters):
    if (filters.get("variant") or MAIN) == INTEREST:
        return tuple(column for column in MONEY_COLUMNS if column[0] in INTEREST_COLUMNS)
    return MONEY_COLUMNS


def is_overdue(row, date_to):
    """A loan past its end date that still has principal (docs "Оформлення")."""
    return bool(row.get("loan") and row.get("end_date") and flt(row.get("principal_closing")) > 0
                and getdate(row["end_date"]) < getdate(date_to))


def _format_rows(rows, filters):
    """Service keys of the formatting: `tones` (overdue loan → red, negative figure → negative) and `bold` (groups)."""
    date_to = filters.get("date_to")
    for row in rows:
        tones = {f: NEGATIVE for f, _label in MONEY_COLUMNS if flt(row.get(f)) < 0}
        if is_overdue(row, date_to):
            row["overdue"] = 1
            tones["_row"] = OVERDUE
        row["tones"] = tones
        row["bold"] = 1 if row.get("is_group") else 0


# columns whose amounts are made of documents, with the document kinds behind them
_DOC_COLUMNS = {
    "received": ("Bank Receipt",),
    "repaid": ("Bank Payment",),
    "interest_paid": ("Bank Payment",),
    "interest_accrued": ("Loan Interest Accrual",),
    "principal_opening": ("Bank Receipt", "Bank Payment"),
    "principal_closing": ("Bank Receipt", "Bank Payment"),
    "interest_due": ("Loan Interest Accrual", "Bank Payment"),
}


def _row_loans(key, filters):
    """Names of the loans a row stands for: the loan itself, or the loans of its lender / term group."""
    if key.get("loan"):
        return [key["loan"]]
    conditions = {"organization": filters.organization, "deletion_mark": 0}
    for field in ("lender", "term_kind", "loan_kind"):
        value = key.get(field) or (filters.get(field) if field != "term_kind" else None)
        if value:
            conditions[field] = value
    if filters.get("loan"):
        conditions["name"] = filters.loan
    return frappe.get_all("Loan", filters=conditions, pluck="name")


def drilldown(row_key, column, filters=None):
    """What a double click opens: the loan card (on the label), or the registrar documents behind the amount."""
    _check_access()
    filters = validate_filters(_loads(filters))
    filters = apply_variant(filters)
    key = _loads(row_key) or {}
    if isinstance(key, str):
        key = {"loan": key}
    key = {k: v for k, v in key.items() if k in ("loan", "lender", "term_kind") and v not in (None, "")}
    if column in (None, "", "label", "currency", "annual_rate", "end_date"):
        return {"doctype": "Loan", "name": key["loan"]} if key.get("loan") else None
    if column not in _DOC_COLUMNS:
        frappe.throw(_("Невідома колонка: {0}").format(column))

    loans = _row_loans(key, filters)
    if not loans:
        return []
    date_from, date_to = getdate(filters.date_from), getdate(filters.date_to)
    # turnover columns: inside the period; balances: all documents up to the date of the balance
    if column in ("received", "repaid", "interest_paid", "interest_accrued"):
        start, end = date_from, date_to
    else:
        start, end = getdate("1900-01-01"), add_days(date_from, -1) if column == "principal_opening" else date_to

    rows = []
    if "Bank Receipt" in _DOC_COLUMNS[column]:
        for d in frappe.db.sql(
            """select posting_date, name, document_amount amount from `tabBank Receipt`
            where docstatus = 1 and operation_kind = 'loan_received' and loan in %s
              and posting_date between %s and %s""", (loans, start, end), as_dict=True):
            rows.append({"date": d.posting_date, "document_type": "Bank Receipt", "document": d.name, "amount": flt(d.amount, 2)})
    if "Bank Payment" in _DOC_COLUMNS[column]:
        for d in frappe.db.sql(
            """select posting_date, name, document_amount, interest_amount from `tabBank Payment`
            where docstatus = 1 and operation_kind = 'loan_repayment' and loan in %s
              and posting_date between %s and %s""", (loans, start, end), as_dict=True):
            interest = flt(d.interest_amount)
            amount = interest if column == "interest_paid" else flt(d.document_amount) - interest
            if column == "interest_due":
                amount = interest
            if column in ("repaid", "principal_opening", "principal_closing", "interest_paid", "interest_due") and not amount:
                continue
            rows.append({"date": d.posting_date, "document_type": "Bank Payment", "document": d.name, "amount": flt(amount, 2)})
    if "Loan Interest Accrual" in _DOC_COLUMNS[column]:
        for d in frappe.db.sql(
            """select a.posting_date, a.name, sum(r.amount_currency) amount
            from `tabLoan Interest Accrual Row` r join `tabLoan Interest Accrual` a on a.name = r.parent
            where a.docstatus = 1 and r.loan in %s and a.posting_date between %s and %s
            group by a.name, a.posting_date""", (loans, start, end), as_dict=True):
            rows.append({"date": d.posting_date, "document_type": "Loan Interest Accrual", "document": d.name, "amount": flt(d.amount, 2)})
    rows.sort(key=lambda r: (str(r["date"]), r["document"]))
    return rows


@frappe.whitelist()
def get_drilldown(row_key, column, filters=None):
    return drilldown(row_key, column, filters)


def header(filters=None):
    """Header of the report: title, organization and period."""
    filters = frappe._dict(_loads(filters) or {})
    organization = filters.get("organization")
    title = (frappe.db.get_value("Organization", organization, "title") or organization) if organization else _("Усі")
    p_from, p_to = filters.get("date_from"), filters.get("date_to")
    period = f"{formatdate(p_from, 'dd.mm.yyyy')} — {formatdate(p_to, 'dd.mm.yyyy')}" if p_from and p_to else ""
    lines = [f"{_('Організація')}: {title}", f"{_('Період')}: {period}"]
    return {"title": _(TITLE), "lines": lines, "text": " · ".join([_(TITLE), *lines]),
            "organization": title, "period": period}


@frappe.whitelist()
def get_header(filters=None):
    _check_access()
    return header(filters)


def table_model(filters=None):
    """Table model of `frappe.beeone.report_export`: the rows as the screen shows them."""
    from frappe.beeone import report_tones

    filters = frappe._dict(_loads(filters) or {})
    columns, data = execute(frappe._dict(filters, _table=1))
    head = header(filters)
    rows = []
    for row in data:
        color = report_tones.NEGATIVE
        fmt = {f: {"color": color} for f, tone in row["tones"].items() if tone == NEGATIVE}
        if row.get("overdue"):
            fmt.update({c["fieldname"]: {"color": color} for c in columns})
        rows.append({
            "kind": "group" if row.get("is_group") else "row",
            "level": row.get("indent") or 0,
            "bold": bool(row.get("bold")),
            "cells": {c["fieldname"]: row.get(c["fieldname"]) for c in columns},
            "format": fmt,
        })
    return {
        "title": head["title"],
        "lines": head["lines"],
        "columns": [
            {"key": c["fieldname"], "label": _(c["label"]),
             "kind": "label" if c["fieldname"] == "label" else "money" if c.get("fieldtype") == "Float" and c.get("precision") == 2 else "text"}
            for c in columns
        ],
        "rows": rows,
    }


def export(filters=None, file_type="xlsx"):
    """(file name, content) of the report in Excel or PDF."""
    from frappe.beeone import report_export

    _check_access()
    table = table_model(filters)
    if file_type == "pdf":
        return "loans_report.pdf", report_export.to_pdf(table)
    if file_type == "xlsx":
        return "loans_report.xlsx", report_export.to_xlsx(table)
    frappe.throw(_("Невірний формат експорту"))


@frappe.whitelist()
def export_file(filters=None, file_type="xlsx"):
    name, content = export(filters, file_type)
    frappe.response["filename"] = name
    frappe.response["filecontent"] = content
    frappe.response["type"] = "binary"


def get_columns(filters=None):
    filters = apply_variant(frappe._dict(filters or {}))
    columns = [
        {"fieldname": "label", "label": "Кредитор / кредит", "fieldtype": "Data", "width": 300},
        {"fieldname": "currency", "label": "Валюта", "fieldtype": "Link", "options": "Currency", "width": 80},
        {"fieldname": "annual_rate", "label": "Ставка, %", "fieldtype": "Float", "precision": 4, "width": 90},
    ]
    for fieldname, label in _money_columns(filters):
        columns.append({"fieldname": fieldname, "label": label, "fieldtype": "Float", "precision": 2, "width": 130})
    columns.append({"fieldname": "end_date", "label": "Дата погашення", "fieldtype": "Date", "width": 110})
    return columns


def _period_sums(loan, date_from, date_to):
    """(received, repaid principal, interest accrued, interest paid) of posted documents inside the period."""
    received = flt(frappe.db.sql(
        """select coalesce(sum(document_amount), 0) from `tabBank Receipt`
        where docstatus = 1 and operation_kind = 'loan_received' and loan = %s
          and posting_date between %s and %s""",
        (loan, date_from, date_to))[0][0])
    paid, interest_paid = frappe.db.sql(
        """select coalesce(sum(document_amount), 0), coalesce(sum(interest_amount), 0)
        from `tabBank Payment`
        where docstatus = 1 and operation_kind = 'loan_repayment' and loan = %s
          and posting_date between %s and %s""",
        (loan, date_from, date_to))[0]
    accrued = flt(frappe.db.sql(
        """select coalesce(sum(r.amount_currency), 0)
        from `tabLoan Interest Accrual Row` r
        join `tabLoan Interest Accrual` a on a.name = r.parent
        where a.docstatus = 1 and r.loan = %s and a.posting_date between %s and %s""",
        (loan, date_from, date_to))[0][0])
    return received, flt(paid) - flt(interest_paid), accrued, flt(interest_paid)


def _loan_row(loan, date_from, date_to):
    received, repaid, accrued, interest_paid = _period_sums(loan.name, date_from, date_to)
    return {
        "label": loan.loan_title,
        "loan": loan.name,
        "currency": loan.currency,
        "annual_rate": flt(loan.annual_rate),
        "principal_opening": principal_balance(loan.name, add_days(date_from, -1)),
        "received": received,
        "repaid": repaid,
        "principal_closing": principal_balance(loan.name, date_to),
        "interest_accrued": accrued,
        "interest_paid": interest_paid,
        "interest_due": interest_balance(loan.name, date_to),
        "end_date": loan.end_date,
        "indent": 1,
    }


def _lender_names(names):
    if not names:
        return {}
    return {
        row.name: row.counterparty_name
        for row in frappe.get_all("Counterparty", filters={"name": ["in", list(names)]},
                                  fields=["name", "counterparty_name"])
    }


def get_data(filters):
    """Group -> loan rows (lender, term or none by the variant); group totals in UAH at the rate on date_to,
    loan rows in the loan currency."""
    filters = apply_variant(frappe._dict(filters))
    money = [fieldname for fieldname, _label in _money_columns(filters)]
    grouping = GROUPING[filters.get("variant") or MAIN]
    date_from, date_to = getdate(filters.date_from), getdate(filters.date_to)
    conditions = {"organization": filters.organization, "deletion_mark": 0}
    for key in ("lender", "loan_kind"):
        if filters.get(key):
            conditions[key] = filters[key]
    if filters.get("loan"):
        conditions["name"] = filters.loan
    loans = frappe.get_all(
        "Loan", filters=conditions,
        fields=["name", "loan_title", "lender", "term_kind", "loan_kind", "currency", "annual_rate", "start_date",
                "end_date"])
    lender_names = _lender_names({loan.lender for loan in loans})
    if grouping == "term":
        loans.sort(key=lambda loan: (TERM_ORDER.index(loan.term_kind) if loan.term_kind in TERM_ORDER else len(TERM_ORDER),
                                     loan.start_date or date_to, loan.name))
    else:
        loans.sort(key=lambda loan: ((lender_names.get(loan.lender) or loan.lender or "").casefold(),
                                     loan.lender, loan.start_date or date_to, loan.name))

    chosen = filters.get("_levels")
    groups, order, loan_rows = {}, [], []
    for loan in loans:
        row = _loan_row(loan, date_from, date_to)
        if filters.get("open_only") and not row["principal_closing"] and not row["interest_due"]:
            continue
        row["lender"] = loan.lender
        row["term_kind"] = loan.term_kind
        if chosen:
            row["loan_kind"] = loan.loan_kind
            loan_rows.append(row)
            continue
        key = None if grouping is None else loan.term_kind if grouping == "term" else loan.lender
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(row)

    if chosen:
        return _grouped(loan_rows, chosen, lender_names, money, date_to)

    data = []
    for key in order:
        rows = groups[key]
        if grouping is None:
            for row in rows:
                row["indent"] = 0
            data.extend(rows)
            continue
        if grouping == "term":
            group = {"label": _(TERM_LABELS.get(key, key or "")), "term_kind": key, "indent": 0, "is_group": 1}
        else:
            group = {"label": lender_names.get(key) or key, "lender": key, "indent": 0, "is_group": 1}
        for fieldname in money:
            group[fieldname] = flt(sum(_to_uah(row[fieldname], row["currency"], date_to) for row in rows), 2)
        data.append(group)
        data.extend(rows)
    return data


def get_report_structure(filters=None):
    """The tab «Структура»: lender → loan by default (term → loan in «Короткострокові / довгострокові», the loans only
    in «Відсотки за період»); the resources are the principal at the start over the one at the end, received over
    repaid and the interest accrued over paid."""
    from beeone_app.ledger.report import structure

    variant = (filters or {}).get("variant") or MAIN
    default = {"lender": ["lender", "loan"], "term": ["term_kind", "loan"]}.get(GROUPING.get(variant), ["loan"])
    return structure.declare(
        [
            ("lender", "Кредитор"),
            ("term_kind", "Строк кредиту"),
            ("loan_kind", "Вид кредиту"),
            ("currency", "Валюта"),
            ("loan", "Кредит"),
        ],
        default,
        [
            ("principal", "Тіло кредиту", (("principal_opening", "Тіло на початок"), ("principal_closing", "Тіло на кінець"))),
            ("movement", "Рух тіла", (("received", "Отримано"), ("repaid", "Погашено тіла"))),
            ("interest", "Відсотки", (("interest_accrued", "Нараховано відсотків"), ("interest_paid", "Сплачено відсотків"))),
        ],
    )


def _grouped(rows, chosen, lender_names, money, date_to):
    """The loans under the levels the user chose; the totals of a group are in UAH at the rate on date_to (as the
    groups of the variants), a loan row stays in its currency."""
    from beeone_app.finance.report import levels

    uah = [{**row, **{f"uah_{m}": _to_uah(row[m], row["currency"], date_to) for m in money}} for row in rows]
    dimensions = {
        "lender": levels.by_field("lender", lambda name: lender_names.get(name) or name),
        "term_kind": (
            lambda r: TERM_ORDER.index(r["term_kind"]) if r["term_kind"] in TERM_ORDER else len(TERM_ORDER),
            lambda r: _(TERM_LABELS.get(r["term_kind"], r["term_kind"] or "")),
        ),
        "loan_kind": levels.by_field("loan_kind", _),
        "currency": levels.by_field("currency"),
    }
    data = levels.group_rows(uah, chosen, dimensions, {f"uah_{m}": "sum" for m in money}, detail="loan")
    if data is None:
        data = [dict(row, indent=0) for row in uah]
    for row in data:
        if row.get("is_group") or levels.GROUP_FIELD in row:
            row["label"] = row.pop(levels.GROUP_FIELD, "")
            for m in money:
                row[m] = flt(row.get(f"uah_{m}"), 2)
            for field in ("loan", "currency", "annual_rate", "end_date"):
                row.pop(field, None)
            row["is_group"] = 1
        for m in money:
            row.pop(f"uah_{m}", None)
    return data


def _to_uah(amount, currency, date):
    if not amount:
        return 0
    from beeone_app.company.currency_rates import to_accounting

    return to_accounting(amount, currency, date)



def _default_organization():
    """The main organization of the user, else the one of the accounting settings, else the first one."""
    from beeone_app.company.settings import get_setting

    return (
        frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
        or get_setting("default_organization")
        or frappe.db.get_value("Organization", {}, "name")
    )

def execute(filters=None):
    """Validated filters -> (columns, rows)."""
    filters = _loads(filters)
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
    filters = apply_variant(filters)
    from beeone_app.ledger.report import structure

    declared, settings = get_report_structure(filters), structure.settings_of(REPORT)
    filters._levels = structure.chosen_levels(declared, settings)
    if filters._levels == declared["default"]:
        filters._levels = None
    data = get_data(filters)
    _format_rows(data, filters)
    if filters.get("_table"):
        return get_columns(filters), data
    return structure.stack(get_columns(filters), data, declared, settings)
