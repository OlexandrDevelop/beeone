# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-255: Script Report «Founder Settlements Report» (Розрахунки із засновниками).

Source of truth: docs/бухоблік/звіт-розрахунки-із-засновниками.md. Rows are the founders (by name) and the total of
the organization. Amounts are read from Ledger Entry by the subconto «Контрагенти» of accounts 46, 671, 672.
"""

import frappe
from frappe import _
from frappe.utils import add_days, flt, formatdate, getdate, today

from beeone_app.ledger.policy import organizations_with_ledger
from beeone_app.ledger.report import structure
from beeone_app.ledger.report.ledger_account_trial_balance import ledger_account_trial_balance as osv

REPORT = "Founder Settlements Report"
ROLES = ("Головний бухгалтер", "Керівник")

REGISTER = "Ledger Entry"
KIND = "counterparty"
SLOTS = (1, 2, 3)
CAPITAL, DIVIDENDS, OTHER_PAYMENTS = "46", "671", "672"
PROFIT_USED = "443"
TAX_ACCOUNTS = ("641", "642")
MONEY_ACCOUNTS = ("30", "31")
AMOUNT_COLUMNS = ("unpaid_capital", "opening", "accrued", "taxes", "paid", "closing")

PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
NO_ORGANIZATION = "Не вказано організацію"
NO_LEDGER = "Організація {0} не веде бухгалтерський облік або недоступна"
NO_ACCESS = "Немає доступу до звіту «Розрахунки із засновниками»"
HEADER = "Організація: {0}"
PERIOD_LINE = "Період: {0} – {1}"
TOTAL = "Разом"


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


@frappe.whitelist()
def get_default_organization():
    check_access()
    return osv._main_organization()


def defaults(on_date=None):
    day = getdate(on_date or today())
    choices = osv.organization_choices(day)
    org = osv._main_organization()
    if org and org not in choices:
        org = choices[0] if choices else None
    return {"organization": org or (choices[0] if choices else None), "date_from": getdate(f"{day.year}-01-01"), "date_to": day, "founder": None}


def prepare_filters(filters):
    filters = frappe._dict(filters or {})
    for key, value in defaults().items():
        if filters.get(key) in (None, ""):
            filters[key] = value
    return filters


def validate_filters(filters):
    if not filters.get("organization"):
        frappe.throw(_(NO_ORGANIZATION))
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))
    if filters.organization not in osv.organization_choices(filters.date_to):
        frappe.throw(_(NO_LEDGER).format(filters.organization))


def get_report_structure(filters=None):
    """The tab «Структура»: the rows are the founders (the only level); the resources are the debt at the start over
    the one at the end and the movements of the period (accrued, withheld, paid) one under another."""
    return structure.declare(
        [("founder", "Founder")],
        resources=[
            ("debt", "Debt", [("opening", "Debt at Start"), ("closing", "Payable (Debt at End)")]),
            (
                "movement",
                "Movement",
                [("accrued", "Dividends Accrued"), ("taxes", "Taxes Withheld"), ("paid", "Paid")],
            ),
        ],
    )


def execute(filters=None):
    check_access()
    filters = prepare_filters(filters)
    if not filters.organization or filters.organization not in osv.organization_choices(filters.date_to):
        return get_columns(), [], []
    validate_filters(filters)
    columns, data = structure.stack(
        get_columns(), get_data(filters), get_report_structure(filters), structure.settings_of(REPORT), bold=False
    )
    return columns, data, get_header(filters)


def get_columns():
    columns = [{"fieldname": "founder", "label": _("Founder"), "fieldtype": "Link", "options": "Counterparty", "width": 260}]
    labels = {
        "unpaid_capital": "Unpaid Capital at End",
        "opening": "Debt at Start",
        "accrued": "Dividends Accrued",
        "taxes": "Taxes Withheld",
        "paid": "Paid",
        "closing": "Payable (Debt at End)",
    }
    for fieldname in AMOUNT_COLUMNS:
        columns.append({"fieldname": fieldname, "label": _(labels[fieldname]), "fieldtype": "Currency", "precision": 2, "width": 150})
    return columns


def get_header(filters):
    return [
        _(HEADER).format(filters.organization),
        _(PERIOD_LINE).format(formatdate(filters.date_from, "dd.mm.yyyy"), formatdate(filters.date_to, "dd.mm.yyyy")),
    ]


def _founder_expr(side):
    """SQL expression: the counterparty subconto of the side of the entry."""
    whens = " ".join(f"WHEN subconto_{side}_kind_{i} = %s THEN subconto_{side}_{i}" for i in SLOTS)
    return f"CASE {whens} END", [KIND] * len(SLOTS)


def _account_like(column, codes):
    """The accounts and their subaccounts: the account code is the name, subaccounts extend it."""
    return "(" + " OR ".join(f"{column} LIKE %s" for _code in codes) + ")", [f"{code}%" for code in codes]


def _sum_by_founder(organization, side, accounts, date_from=None, date_to=None, corr_accounts=None, founder=None):
    """{founder: Σ amount} of the entries where `accounts` stand on `side` (dr/cr), with the optional correspondent."""
    other = "cr" if side == "dr" else "dr"
    expr, params = _founder_expr(side)
    own_sql, own_params = _account_like(f"account_{side}", accounts)
    where = ["organization = %s", own_sql]
    values = [*params, organization, *own_params]
    if corr_accounts:
        corr_sql, corr_params = _account_like(f"account_{other}", corr_accounts)
        where.append(corr_sql)
        values.extend(corr_params)
    if date_from is not None:
        where.append("posting_date >= %s")
        values.append(getdate(date_from))
    if date_to is not None:
        where.append("posting_date < %s")
        values.append(add_days(getdate(date_to), 1))
    rows = frappe.db.sql(
        f"SELECT {expr} AS founder, SUM(amount) FROM `tab{REGISTER}` WHERE {' AND '.join(where)} GROUP BY founder",
        values,
    )
    return {founder_name: flt(total) for founder_name, total in rows if founder_name}


def _balance(organization, accounts, date_to, debit_side=True):
    """{founder: balance} up to and including date_to; debit minus credit, or credit minus debit."""
    debit = _sum_by_founder(organization, "dr", accounts, date_to=date_to)
    credit = _sum_by_founder(organization, "cr", accounts, date_to=date_to)
    sign = 1 if debit_side else -1
    return {
        name: sign * (debit.get(name, 0) - credit.get(name, 0)) for name in set(debit) | set(credit)
    }


def calculate(filters):
    """{founder: {column: amount}} for every founder with a non-zero value."""
    org, date_from, date_to = filters.organization, filters.date_from, filters.date_to
    liabilities = (DIVIDENDS, OTHER_PAYMENTS)
    parts = {
        "unpaid_capital": _balance(org, (CAPITAL,), date_to, True),
        "opening": _balance(org, liabilities, add_days(getdate(date_from), -1), False),
        "accrued": _sum_by_founder(org, "cr", (DIVIDENDS,), date_from, date_to, (PROFIT_USED,)),
        "taxes": _sum_by_founder(org, "dr", (DIVIDENDS,), date_from, date_to, TAX_ACCOUNTS),
        "paid": _sum_by_founder(org, "dr", liabilities, date_from, date_to, MONEY_ACCOUNTS),
        "closing": _balance(org, liabilities, date_to, False),
    }
    result = {}
    for column, values in parts.items():
        for name, amount in values.items():
            if filters.get("founder") and name != filters.founder:
                continue
            result.setdefault(name, dict.fromkeys(AMOUNT_COLUMNS, 0.0))[column] = flt(amount, 2)
    return {name: row for name, row in result.items() if any(row.values())}


def _title(name):
    return frappe.db.get_value("Counterparty", name, "counterparty_name") or name


def get_data(filters):
    founders = calculate(filters)
    rows = []
    for name in sorted(founders, key=lambda n: (_title(n).casefold(), n)):
        rows.append(frappe._dict(founder=name, founder_name=_title(name), **founders[name]))
    total = frappe._dict(founder=_(TOTAL), is_total=1, bold=1)
    for column in AMOUNT_COLUMNS:
        total[column] = flt(sum(row[column] for row in rows), 2)
    return [*rows, total] if rows else []


def check_identity(filters):
    """Rows where closing != opening + accrued − taxes − paid (the other 672 movements are the cause)."""
    return [
        row.founder
        for row in get_data(filters)
        if not row.get("is_total") and flt(row.closing - (row.opening + row.accrued - row.taxes - row.paid), 2)
    ]
