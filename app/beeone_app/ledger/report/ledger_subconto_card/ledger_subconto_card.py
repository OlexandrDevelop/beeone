# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""BUH-248: Script Report «Ledger Subconto Card» (Картка субконто): the entries of a subconto value with a running balance.

Source of truth: docs/бухоблік/звіт-картка-субконто.md. The value stands on the debit side, on the credit side
or on both; an entry with the value on both sides gives both the debit and the credit amount in one row.
The balance is folded over all the accounts of the selection.
"""

import json

import frappe
from frappe import _
from frappe.utils import add_days, flt, formatdate, get_first_day, get_last_day, getdate, nowdate

from beeone_app.ledger.report.ledger_account_card.ledger_account_card import (
    DEFAULT_LIMIT,
    ENTRY_FIELDS,
    OPENING,
    REGISTER,
    SLOTS,
    TURNOVER,
    CLOSING,
    _registrar_text,
    _subconto_filters,
)
from beeone_app.ledger.report import bands, structure
from beeone_app.ledger.report.ledger_subconto_trial_balance import ledger_subconto_trial_balance as lstb

REPORT = "Ledger Subconto Card"
ROLES = ("Бухгалтер", "Головний бухгалтер", "Керівник", "Адміністратор")
MIN_KINDS = 1
MAX_KINDS = 3
SIDES = ("dr", "cr")
VARIANTS = {"counterparty": "Контрагенти", "employee": "Працівники"}

VALUE_REQUIRED = "Вкажіть значення субконто"
KINDS_COUNT = "Вкажіть від 1 до 3 видів субконто"
PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
NO_ORGANIZATION = "Не вказано організації"
NO_ACCESS = "Немає доступу до звіту «Картка субконто»"
TRUNCATED = "Показано перші {0} проводок; звузьте період або відбори"
HEADER = "Картка субконто: {0} за {1} – {2}"
ORGANIZATION_LINE = "Організація: {0}"


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


def apply_defaults(filters):
    today = getdate(nowdate())
    if not filters.get("date_from"):
        filters.date_from = get_first_day(today)
    if not filters.get("date_to"):
        filters.date_to = get_last_day(today)
    if not filters.get("organization"):
        filters.organization = _organization()
    if not filters.get("limit"):
        filters.limit = DEFAULT_LIMIT
    filters.accounts = lstb.as_list(filters.get("accounts"))


def _organization():
    from beeone_app.ledger.report.ledger_account_trial_balance import ledger_account_trial_balance as osv

    return osv._main_organization()


def _pairs(filters):
    """[(kind, [values])] of the filled rows of the subconto table."""
    return _subconto_filters(filters.get("subconto_filters"))


def validate_filters(filters):
    """The error text of an invalid parameter is thrown; a missing value is not an error (see `execute`)."""
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))
    if isinstance(filters.get("organization"), (list, tuple, set)) or not filters.get("organization"):
        frappe.throw(_(NO_ORGANIZATION))
    if int(filters.limit) <= 0:
        frappe.throw(_("Row limit must be positive"))
    kinds = [kind for kind, _values in _pairs(filters)]
    if len(kinds) > MAX_KINDS or len(set(kinds)) != len(kinds):
        frappe.throw(_(KINDS_COUNT))


def get_report_structure(filters=None):
    """The tab «Структура»: the entries by date (default) or under the levels the user chooses; the amount and the
    balance, Dr over Cr."""
    return structure.declare(
        [("day", "Date"), ("document", "Document"), ("account_dr", "Debit Account"), ("account_cr", "Credit Account")],
        ["day"],
        [
            ("amount", "Amount", (("debit", "Debit"), ("credit", "Credit"))),
            ("balance", "Balance", (("balance_dr", "Balance Debit"), ("balance_cr", "Balance Credit"))),
        ],
    )


def _regroup(lines, levels):
    """The entries under the levels the user chose, with the turnovers of every group."""
    dimensions = {
        "day": (lambda r: r.posting_date, lambda r: formatdate(r.posting_date, "dd.mm.yyyy")),
        "document": (lambda r: r.registrar_name or "", lambda r: r.registrar or ""),
        "account_dr": (lambda r: r.account_dr or "", lambda r: r.account_dr or ""),
        "account_cr": (lambda r: r.account_cr or "", lambda r: r.account_cr or ""),
    }
    rows = structure.regroup(
        lines, levels, dimensions, dict.fromkeys(("debit", "credit"), "sum"), label_field="registrar", detail=True
    )
    return [frappe._dict(row) for row in rows]


def execute(filters=None):
    check_access()
    filters = frappe._dict(filters or {})
    apply_defaults(filters)
    validate_filters(filters)
    if not _pairs(filters):
        frappe.msgprint(_(VALUE_REQUIRED), alert=True)
        return get_columns(), [], _(VALUE_REQUIRED)
    report = get_report_structure(filters)
    settings = structure.settings_of(REPORT)
    filters._levels = structure.chosen_levels(report, settings)
    data, truncated = get_data(filters)
    message = get_header(filters)
    if truncated:
        message.append(_(TRUNCATED).format(int(filters.limit)))
    columns, data = structure.stack(get_columns(), data, report, settings, bold=False)
    return columns, data, message


def get_columns(filters=None):
    """As in 1C: «Період», «Документ», «Операція» take both rows of the header; the band «Дебет» stands over
    «Рахунок» and «Сума», the band «Кредит» likewise; the band «Поточне сальдо» over «Дебет» | «Кредит»."""
    debit, credit, balance = bands.side_label("dr"), bands.side_label("cr"), _(bands.CURRENT_BALANCE)
    return [
        {"fieldname": "posting_date", "label": _("Період"), "fieldtype": "Date", "width": 100},
        {"fieldname": "registrar", "label": _("Document"), "fieldtype": "Data", "width": 240},
        {"fieldname": "content", "label": _("Operation"), "fieldtype": "Data", "width": 200},
        {"fieldname": "account_dr", "label": _("Account"), "bo_band": debit, "fieldtype": "Data", "width": 80},
        {"fieldname": "debit", "label": _("Amount"), "bo_band": debit, "fieldtype": "Currency", "precision": 2, "width": 120},
        {"fieldname": "account_cr", "label": _("Account"), "bo_band": credit, "fieldtype": "Data", "width": 80},
        {"fieldname": "credit", "label": _("Amount"), "bo_band": credit, "fieldtype": "Currency", "precision": 2, "width": 120},
        {"fieldname": "balance_dr", "label": debit, "bo_band": balance, "fieldtype": "Currency", "precision": 2, "width": 120},
        {"fieldname": "balance_cr", "label": credit, "bo_band": balance, "fieldtype": "Currency", "precision": 2, "width": 120},
    ]


def _side_where(filters, side, date_from=None, date_to=None):
    """SQL conditions of the entries where the value (all the rows of the subconto table) stands on `side`."""
    where, params = ["organization = %s"], [filters.organization]
    if date_from is not None:
        where.append("posting_date >= %s")
        params.append(getdate(date_from))
    if date_to is not None:
        where.append("posting_date < %s")
        params.append(add_days(getdate(date_to), 1))
    if filters.accounts:
        where.append(f"account_{side} IN ({', '.join(['%s'] * len(filters.accounts))})")
        params.extend(filters.accounts)
    for kind, values in _pairs(filters):
        slots = []
        for i in SLOTS:
            slots.append(f"(subconto_{side}_kind_{i} = %s AND subconto_{side}_{i} IN ({', '.join(['%s'] * len(values))}))")
            params.extend([kind, *values])
        where.append(f"({' OR '.join(slots)})")
    return " AND ".join(where), params


def _read_side(filters, side, limit):
    where, params = _side_where(filters, side, filters.date_from, filters.date_to)
    columns = ", ".join(f"`{f}`" for f in ENTRY_FIELDS)
    return frappe.db.sql(
        f"SELECT {columns} FROM `tab{REGISTER}` WHERE {where} "
        "ORDER BY posting_date ASC, posting_time ASC, registrar ASC, line_no ASC, name ASC LIMIT %s",
        [*params, limit + 1],
        as_dict=True,
    )


def _side_sum(filters, side, date_from=None, date_to=None):
    where, params = _side_where(filters, side, date_from, date_to)
    return flt(frappe.db.sql(f"SELECT SUM(amount) FROM `tab{REGISTER}` WHERE {where}", params)[0][0], 2)


def _fold(value):
    """(debit, credit) columns of a signed balance: the folded balance has one side only."""
    value = flt(value, 2)
    return (value if value > 0 else 0.0, -value if value < 0 else 0.0)


def _balance_row(title, value):
    balance_dr, balance_cr = _fold(value)
    return frappe._dict(registrar=_(title), balance_dr=balance_dr, balance_cr=balance_cr)


def get_data(filters):
    """Rows of the card and the flag of truncation by the row limit."""
    limit = int(filters.limit)
    entries = {}
    for side in SIDES:
        for row in _read_side(filters, side, limit):
            entry = entries.setdefault(row.name, row)
            entry["on_" + side] = True
    ordered = sorted(
        entries.values(),
        key=lambda r: (r.posting_date, r.posting_time, r.registrar or "", r.line_no or 0, r.name),
    )
    truncated = len(ordered) > limit
    ordered = ordered[:limit]

    day = add_days(getdate(filters.date_from), -1)
    opening = flt(_side_sum(filters, "dr", None, day) - _side_sum(filters, "cr", None, day), 2)
    balance = opening
    lines = []
    for row in ordered:
        amount = flt(row.amount)
        debit = amount if row.get("on_dr") else 0.0
        credit = amount if row.get("on_cr") else 0.0
        balance = flt(balance + debit - credit, 2)
        balance_dr, balance_cr = _fold(balance)
        lines.append(
            frappe._dict(
                posting_date=row.posting_date,
                registrar=_registrar_text(row),
                registrar_type=row.registrar_type,
                registrar_name=row.registrar,
                content=row.content,
                account_dr=row.account_dr,
                account_cr=row.account_cr,
                debit=debit,
                credit=credit,
                balance_dr=balance_dr,
                balance_cr=balance_cr,
            )
        )

    if truncated:
        # the totals cover the whole period, not only the shown rows
        debit = _side_sum(filters, "dr", filters.date_from, filters.date_to)
        credit = _side_sum(filters, "cr", filters.date_from, filters.date_to)
    else:
        debit = sum(flt(line.debit) for line in lines)
        credit = sum(flt(line.credit) for line in lines)
    closing = flt(opening + debit - credit, 2)

    if filters.get("_levels"):
        lines = _regroup(lines, filters._levels)
    data = [_balance_row(OPENING, opening), *lines]
    data.append(frappe._dict(registrar=_(TURNOVER), debit=flt(debit, 2), credit=flt(credit, 2)))
    data.append(_balance_row(CLOSING, closing))
    return data, truncated


def _value_title(kind, value):
    from beeone_app.ledger.report.presentation import Presenter

    return Presenter()(kind, value)


def get_header(filters):
    """Lines above the card: «Картка субконто: {вид} = {значення} за {період}» and the organization."""
    filters = frappe._dict(filters or {})
    apply_defaults(filters)
    selection = "; ".join(
        f"{kind} = {', '.join(str(_value_title(kind, v)) for v in values)}" for kind, values in _pairs(filters)
    )
    return [
        _(HEADER).format(
            selection, formatdate(filters.date_from, "dd.mm.yyyy"), formatdate(filters.date_to, "dd.mm.yyyy")
        ),
        _(ORGANIZATION_LINE).format(filters.get("organization")),
    ]


@frappe.whitelist()
def drill_registrar(registrar_type, registrar):
    """The document of the row: its DocType and name (the form)."""
    if not frappe.has_permission(registrar_type, "read", registrar):
        frappe.throw(_("Not permitted"), frappe.PermissionError)
    return {"doctype": registrar_type, "name": registrar}


@frappe.whitelist()
def drill_movements(registrar_type, registrar):
    """Filters of the list of the entries of the document («Рухи документа»)."""
    if not frappe.has_permission(REGISTER, "read"):
        frappe.throw(_("Not permitted"), frappe.PermissionError)
    return {"registrar_type": registrar_type, "registrar": registrar}


@frappe.whitelist()
def variant_filters(variant, filters=None):
    """Subconto rows of a report variant (Картка контрагента / Картка працівника): the kind is preset, the value is kept."""
    check_access()
    kind = VARIANTS.get(variant)
    if not kind:
        frappe.throw(_("Invalid variant: {0}").format(variant))
    filters = frappe._dict(json.loads(filters) if isinstance(filters, str) else filters or {})
    old = _pairs(filters)
    value = old[0][1][0] if old else ""
    return [{"kind": kind, "value": value}]
