# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-241/242: report structure of the «General Ledger» (Головна книга): parameters, defaults, checks and access.

Source of truth: docs/бухоблік/звіт-головна-книга.md. Calculation (BUH-242): account -> month rows with the balances and turnovers.
"""

import json

import frappe
from frappe import _
from frappe.beeone import accounting_query as aq
from frappe.utils import add_days, add_months, flt, formatdate, get_first_day, get_last_day, getdate, today

from beeone_app.ledger import queries
from beeone_app.ledger.policy import organizations_with_ledger
from beeone_app.ledger.report import structure

REPORT = "General Ledger"
ROLES = ("Головний бухгалтер", "Бухгалтер", "Адміністратор")
LEVEL_ACCOUNT = "Рахунок"
LEVEL_SUBACCOUNT = "Субрахунок"
ACCOUNT_LEVELS = (LEVEL_ACCOUNT, LEVEL_SUBACCOUNT)

PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
NO_ACCESS = "Немає доступу до звіту «Головна книга»"
ORGANIZATION_REQUIRED = "Вкажіть організацію"
ORGANIZATION_NOT_ALLOWED = "Організація {0} не веде бухоблік або недоступна"
OFF_BALANCE_ACCOUNT = "Забалансовий рахунок {0} не входить до головної книги"
INVALID_LEVEL = "Невідомий рівень рахунків: {0}"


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


def organization_choices(on_date=None):
    """Organizations with accounting on the date that the user may see."""
    names = organizations_with_ledger(on_date or today())
    allowed = _allowed_organizations()
    return [name for name in names if allowed is None or name in allowed]


def account_choices():
    """Balance accounts (off-balance ones are not offered)."""
    return frappe.get_all("Ledger Account", filters={"off_balance": 0}, pluck="name", order_by="name")


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


@frappe.whitelist()
def get_organization_choices(txt=""):
    check_access()
    return [{"value": name, "description": ""} for name in organization_choices() if txt.lower() in name.lower()]


@frappe.whitelist()
def get_account_choices(txt=""):
    check_access()
    return [{"value": name, "description": ""} for name in account_choices() if txt.lower() in name.lower()]


def defaults(on_date=None):
    """Default parameter values on the date (the current date when omitted)."""
    day = getdate(on_date or today())
    choices = organization_choices(day)
    organization = _main_organization()
    if organization and organization not in choices:
        organization = choices[0] if choices else None
    return {
        "date_from": day.replace(month=1, day=1),
        "date_to": get_last_day(day),
        "organizations": [organization] if organization else (choices[:1] if choices else []),
        "accounts": [],  # empty = all balance accounts
        "by_corr": 1,
        "account_level": LEVEL_ACCOUNT,
    }


def _normalize(filters):
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = frappe._dict(filters or {})
    for key in ("organizations", "accounts"):
        value = filters.get(key)
        if isinstance(value, str):
            filters[key] = json.loads(value) if value.startswith("[") else [value]
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    return filters


def validate_filters(filters):
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))
    if filters.account_level not in ACCOUNT_LEVELS:
        frappe.throw(_(INVALID_LEVEL).format(filters.account_level))
    if not filters.organizations:
        frappe.throw(_(ORGANIZATION_REQUIRED))
    allowed = organization_choices(filters.date_to)
    for organization in filters.organizations:
        if organization not in allowed:
            frappe.throw(_(ORGANIZATION_NOT_ALLOWED).format(organization))
    if filters.accounts:
        off_balance = frappe.get_all(
            "Ledger Account", filters={"name": ["in", list(filters.accounts)], "off_balance": 1}, pluck="name"
        )
        if off_balance:
            frappe.throw(_(OFF_BALANCE_ACCOUNT).format(off_balance[0]))


def get_report_structure(filters=None):
    """The tab «Структура»: account → month as the report groups by default; the resources are the balances and the
    turnover, Dr over Cr."""
    return structure.declare(
        [("account", "Account"), ("month", "Month")],
        resources=[
            ("opening", "Opening Balance", [("opening_dr", "Dr"), ("opening_cr", "Cr")]),
            ("turnover", "Turnover", [("turnover_dr", "Dr"), ("turnover_cr", "Cr")]),
            ("closing", "Closing Balance", [("closing_dr", "Dr"), ("closing_cr", "Cr")]),
        ],
    )


def execute(filters=None):
    check_access()
    filters = _normalize(filters)
    if not filters.organizations or not organization_choices(filters.date_to):
        return columns(filters, []), [], None
    validate_filters(filters)
    report = get_report_structure(filters)
    settings = structure.settings_of(REPORT)
    data, corr_accounts = _data(filters)
    levels = structure.chosen_levels(report, settings)
    if levels:
        data = _regroup(data, levels, corr_accounts)
    cols, data = structure.stack(columns(filters, corr_accounts), data, report, settings, bold=False)
    return cols, data, None


def _regroup(data, levels, corr_accounts):
    """The month rows under the levels the user chose; a balance is the one of the first / last month of an account."""
    account = lambda row: row["drill_account"]  # noqa: E731
    measures = {f"turnover_{side}": "sum" for side in ("dr", "cr")}
    measures.update({f"corr:{code}": "sum" for code in corr_accounts})
    measures.update({f"opening_{side}": ("first", account) for side in ("dr", "cr")})
    measures.update({f"closing_{side}": ("last", account) for side in ("dr", "cr")})
    dimensions = {
        "account": (account, lambda row: row["account"]),
        "month": (lambda row: row["month"], lambda row: row["month"], lambda row: row["drill_month_from"]),
    }
    return structure.regroup([row for row in data if not row.get("is_total")], levels, dimensions, measures)


def header_text(filters):
    """«Головна книга за {період}» for the print header."""
    return _("General Ledger for {0} - {1}").format(formatdate(filters.date_from), formatdate(filters.date_to))


def _accounts():
    rows = frappe.get_all(
        "Ledger Account",
        filters={"off_balance": 0},
        fields=["name", "parent_account", "account_name", "display_title"],
    )
    return {
        row.name: {"parent": row.parent_account, "title": row.display_title or row.account_name} for row in rows
    }


def _row_accounts(accounts, filters):
    """{account: row account}: at level «Рахунок» a subaccount is rolled up into the topmost selected ancestor."""
    selected = set(filters.accounts or accounts)
    chains = {}
    for code in accounts:
        chain = [code]
        while accounts[chain[-1]]["parent"] in accounts:
            chain.append(accounts[chain[-1]]["parent"])
        chains[code] = chain
    included = {code for code in accounts if selected & set(chains[code])}
    if filters.account_level == LEVEL_SUBACCOUNT:
        return {code: code for code in included}
    return {code: next(c for c in reversed(chains[code]) if c in selected) for code in included}


def _months(date_from, date_to):
    """[(month start, first day, last day)] of the months of the period; the edges are clipped to the period."""
    first, last = getdate(date_from), getdate(date_to)
    out = []
    month = get_first_day(first)
    while month <= last:
        out.append((month, max(month, first), min(get_last_day(month), last)))
        month = add_months(month, 1)
    return out


def _sides(value):
    return (value, 0.0) if value > 0 else (0.0, -value)


def _data(filters):
    precision = 2
    accounts = _accounts()
    owner = _row_accounts(accounts, filters)
    codes = list(owner)
    organizations = list(filters.organizations)
    by_corr = int(filters.by_corr or 0)
    if not codes:
        return [], []

    group = [aq.Group(codes)]
    opening = {}
    for (code, _levels, _cur), values in aq.acc_balance(
        queries.REGISTER, add_days(getdate(filters.date_from), -1), group, organizations=organizations
    ).items():
        opening[owner[code]] = opening.get(owner[code], 0.0) + values["amount"]

    periods = []
    for _start, first, last in _months(filters.date_from, filters.date_to):
        turnovers = {}
        for (code, _levels, _cur), vec in aq.acc_turnover(
            queries.REGISTER, first, add_days(last, 1), group, organizations=organizations
        ).items():
            total = turnovers.setdefault(owner[code], [0.0, 0.0])
            total[0] += vec[0]
            total[1] += vec[1]
        corr = {}
        if by_corr:
            for (code, corr_code), vec in aq.acc_corr_turnover(
                queries.REGISTER, first, add_days(last, 1), group, organizations=organizations
            ).items():
                if vec[0]:
                    by = corr.setdefault(owner[code], {})
                    by[corr_code] = by.get(corr_code, 0.0) + vec[0]
        periods.append((first, turnovers, corr))

    corr_accounts = sorted({c for _first, _t, corr in periods for by in corr.values() for c in by})
    data = []
    for account in sorted(set(owner.values())):
        balance = opening.get(account, 0.0)
        title = accounts[account]["title"]
        label = f"{account} {title}" if title else account
        rows = []
        for first, turnovers, corr in periods:
            dr, cr = turnovers.get(account, (0.0, 0.0))
            if not flt(balance, precision) and not flt(dr, precision) and not flt(cr, precision):
                continue
            closing = balance + dr - cr
            rows.append(_row(label, account, first.strftime("%m.%Y"), balance, dr, cr, closing, corr.get(account, {}), precision))
            rows[-1]["drill_month_from"] = str(first)
            rows[-1]["drill_month_to"] = str(min(get_last_day(first), getdate(filters.date_to)))
            balance = closing
        if not rows:
            continue
        data.extend(rows)
        total_corr = {}
        for row in rows:
            for key, value in row.items():
                if key.startswith("corr:"):
                    total_corr[key[5:]] = total_corr.get(key[5:], 0.0) + value
        total = _row(
            label, account, "", opening.get(account, 0.0),
            sum(r["turnover_dr"] for r in rows), sum(r["turnover_cr"] for r in rows), balance, total_corr, precision,
        )
        total.update({"is_total": 1, "bold": 1})
        data.append(total)
    return data, corr_accounts


def _row(label, account, month, opening, dr, cr, closing, corr, precision):
    row = {"account": label, "drill_account": account, "month": month}
    for prefix, value in (("opening", opening), ("closing", closing)):
        side_dr, side_cr = _sides(flt(value, precision))
        row[f"{prefix}_dr"], row[f"{prefix}_cr"] = side_dr, side_cr
    row["turnover_dr"], row["turnover_cr"] = flt(dr, precision), flt(cr, precision)
    for code, value in corr.items():
        row[f"corr:{code}"] = flt(value, precision)
    return row


def columns(filters=None, corr_accounts=()):
    cols = [
        {"fieldname": "account", "label": _("Account"), "fieldtype": "Data", "width": 320},
        {"fieldname": "month", "label": _("Month"), "fieldtype": "Data", "width": 90},
    ]

    def money(fieldname, label):
        return {"fieldname": fieldname, "label": label, "fieldtype": "Currency", "precision": 2, "width": 120}

    cols += [money("opening_dr", _("Opening Balance Dr")), money("opening_cr", _("Opening Balance Cr"))]
    cols += [money(f"corr:{code}", _("Dr from Cr of {0}").format(code)) for code in corr_accounts]
    cols += [
        money("turnover_dr", _("Turnover Dr")),
        money("turnover_cr", _("Turnover Cr")),
        money("closing_dr", _("Closing Balance Dr")),
        money("closing_cr", _("Closing Balance Cr")),
    ]
    return cols
