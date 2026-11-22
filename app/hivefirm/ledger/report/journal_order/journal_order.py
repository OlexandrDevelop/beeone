# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-243/244: the «Journal Order» (журнал-ордер і відомість по рахунку).

Source of truth: docs/бухоблік/звіт-журнал-ордер.md. BUH-243: parameters, defaults, period and organization
checks and access. BUH-244: the sections (credit turnovers = journal order, debit turnovers = statement),
rows by correspondent accounts / first subconto / days, opening and closing balances, variants, drill-down.
"""

import json

import frappe
from frappe import _
from frappe.beeone import accounting_query as aq
from frappe.desk.search import get_link_title
from frappe.utils import add_days, add_months, flt, formatdate, get_first_day, getdate, today

from hivefirm.ledger import queries
from hivefirm.ledger.policy import organizations_with_ledger
from hivefirm.ledger.report import structure

REPORT = "Journal Order"
ROLES = ("Бухгалтер", "Головний бухгалтер", "Адміністратор")

PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
NO_ACCESS = "Немає доступу до звіту «Журнал-ордер і відомість по рахунку»"
ORGANIZATION_REQUIRED = "Вкажіть організацію"
ORGANIZATION_NO_LEDGER = "Організація «{0}» не веде бухоблік або недоступна"
ACCOUNT_REQUIRED = "Вкажіть рахунок"
UNKNOWN_VARIANT = "Невідомий варіант звіту: {0}"

VARIANT_MAIN = "main"
# variant -> (label, accounts, by_day, by_subconto); the accounts replace the «Account» parameter when it is empty
VARIANTS = {
    VARIANT_MAIN: ("Журнал-ордер і відомість", (), 0, 0),
    "jo1": ("Журнал-ордер 1 (каса)", ("30",), 1, 0),
    "jo2": ("Журнал-ордер 2 (банк)", ("31",), 1, 0),
    "jo3": ("Журнал-ордер 3 (розрахунки)", ("36", "63"), 0, 1),
}

SIDE_COLUMNS = {"debit": ("dr", "cr"), "credit": ("cr", "dr")}
SLOTS = (1, 2, 3)


def _as_list(value):
    if not value:
        return []
    if isinstance(value, str):
        return [value]
    return list(value)


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _main_organization():
    from hivefirm.company.settings import get_setting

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


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


@frappe.whitelist()
def get_organization_choices(txt=""):
    check_access()
    return [{"value": name, "description": ""} for name in organization_choices() if txt.lower() in name.lower()]


def defaults(on_date=None):
    """Default parameter values on the date (the current date when omitted)."""
    first = get_first_day(getdate(on_date or today()))
    organization = _main_organization()
    return {
        "date_from": first,
        "date_to": add_days(add_months(first, 1), -1),
        "organizations": [organization] if organization else [],
        "subconto_filters": [],
        "by_subconto": 0,
        "by_day": 0,
    }


def validate_filters(filters):
    """Period order, a chosen account, organizations that keep accounting and are allowed by RLS."""
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))
    if filters.get("variant") and filters.variant not in VARIANTS:
        frappe.throw(_(UNKNOWN_VARIANT).format(filters.variant))
    if not filters.get("account") and not VARIANTS.get(filters.get("variant") or VARIANT_MAIN, ("", ()))[1]:
        frappe.throw(_(ACCOUNT_REQUIRED))
    organizations = _as_list(filters.get("organizations"))
    if not organizations:
        frappe.throw(_(ORGANIZATION_REQUIRED))
    available = set(organization_choices(filters.date_to))
    for name in organizations:
        if name not in available:
            frappe.throw(_(ORGANIZATION_NO_LEDGER).format(name))


def prepare(filters):
    check_access()
    filters = frappe._dict(filters or {})
    if isinstance(filters.get("organizations"), str) and filters.organizations.startswith("["):
        filters.organizations = frappe.parse_json(filters.organizations)
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    for key in ("by_subconto", "by_day"):
        filters[key] = int(filters.get(key) or 0)
    variant = VARIANTS.get(filters.get("variant") or "")
    if variant:  # a variant fixes the grouping flags
        filters.by_day, filters.by_subconto = variant[2], variant[3]
    validate_filters(filters)
    return filters


@frappe.whitelist()
def get_variants():
    return [{"value": key, "label": _(label), "accounts": list(accounts), "by_day": by_day, "by_subconto": by_subconto}
            for key, (label, accounts, by_day, by_subconto) in VARIANTS.items()]


def get_columns(filters=None, corr_accounts=()):
    by_day = filters and int(filters.get("by_day") or 0)
    by_subconto = filters and int(filters.get("by_subconto") or 0)
    columns = []
    if by_day or by_subconto:
        label = _("Subconto / Date") if by_subconto else _("Date")
        columns.append({"fieldname": "group_value", "label": label, "fieldtype": "Data", "width": 220})
        columns += [
            {"fieldname": f"corr:{code}", "label": code, "fieldtype": "Currency", "precision": 2, "width": 110}
            for code in corr_accounts
        ]
    else:
        columns.append({"fieldname": "corr_account", "label": _("Correspondent Account"), "fieldtype": "Data", "width": 260})
    columns += [
        {"fieldname": "amount", "label": _("Amount"), "fieldtype": "Currency", "precision": 2, "width": 140},
        {"fieldname": "opening", "label": _("Opening Balance"), "fieldtype": "Currency", "precision": 2, "width": 140},
        {"fieldname": "closing", "label": _("Closing Balance"), "fieldtype": "Currency", "precision": 2, "width": 140},
    ]
    return columns


def header_text(filters):
    """«Журнал-ордер і відомість по рахунку за {період}» for the print header."""
    return _("Journal Order for {0} - {1}").format(formatdate(filters.date_from), formatdate(filters.date_to))


def _with_subaccounts(account):
    """The account and all its subaccounts (the chart is a plain parent tree)."""
    result, level = [account], [account]
    while level:
        level = frappe.get_all("Ledger Account", filters={"parent_account": ["in", level]}, pluck="name")
        result.extend(name for name in level if name not in result)
    return result


def _account_label(account):
    row = frappe.db.get_value("Ledger Account", account, ["account_name", "display_title"], as_dict=True) or {}
    title = row.get("display_title") or row.get("account_name")
    return f"{account} {title}" if title and title != account else account


def _filter_rows(value):
    """[(kind, [values])] of the subconto filters (a table of kind/value rows or a {kind: value} mapping)."""
    if isinstance(value, str):
        value = json.loads(value) if value.strip() else None
    if not value:
        return []
    if isinstance(value, dict):
        value = [{"kind": kind, "value": val} for kind, val in value.items()]
    result = []
    for row in value:
        row = frappe._dict(row)
        kind = row.get("kind") or row.get("subconto_kind")
        val = row.get("value") if row.get("value") not in (None, "") else row.get("subconto_value")
        if kind and val not in (None, ""):
            result.append((kind, [val] if isinstance(val, str) else list(val)))
    return result


def _group_filters(account, filters):
    """[(slot 0-based, [values])] of the subconto filters by the slots of the account's kinds."""
    kinds = frappe.get_all(
        "Ledger Account Subconto", filters={"parent": account, "parenttype": "Ledger Account"},
        pluck="subconto_kind", order_by="idx asc",
    )
    return [(kinds.index(kind), values) for kind, values in _filter_rows(filters.get("subconto_filters")) if kind in kinds]


def _section_rows(src, accounts, side, filters, group_filters, organizations):
    """{(group key, corr account): amount} of the account's `side` turnover: Cr for the journal order, Dr for the statement."""
    own, other = SIDE_COLUMNS[side]
    cols = src.entry_cols(side)
    corr = src.m["account"]["credit" if side == "debit" else "debit"]
    w = aq.Where()
    w.add(f"{src.date_field} >= %s", getdate(filters.date_from))
    w.add(f"{src.date_field} < %s", add_days(getdate(filters.date_to), 1))
    w.in_(cols["org"], organizations)
    w.in_(cols["account"], accounts)
    for slot, values in group_filters:
        w.in_(cols["slot"](slot + 1), values)
    select, group = [f"{corr} AS corr"], [corr]
    if filters.by_subconto:
        select += [f"{cols['slot'](1)} AS sub", f"`subconto_{own}_doctype_1` AS sub_doctype"]
        group += [cols["slot"](1), f"`subconto_{own}_doctype_1`"]
    if filters.by_day:
        select.append(f"{src.date_field} AS day")
        group.append(src.date_field)
    rows = frappe.db.sql(
        f"SELECT {', '.join(select)}, SUM({src.m['amount']}) AS total FROM `{src.entries}` "
        f"WHERE {w.sql()} GROUP BY {', '.join(group)}",
        w.params, as_dict=True,
    )
    result = {}
    for row in rows:
        key = (row.get("sub") or "", row.get("sub_doctype") or "", row.get("day") or "")
        result[(key, row.corr or "")] = result.get((key, row.corr or ""), 0.0) + flt(row.total)
    return result


def _group_label(key, filters):
    sub, doctype, day = key
    parts = []
    if filters.by_subconto:
        parts.append((get_link_title(doctype, sub) if doctype and sub else None) or sub or _("Without subconto"))
    if filters.by_day:
        parts.insert(0 if filters.get("_day_first") else len(parts), formatdate(day, "dd.mm.yyyy"))
    return ", ".join(parts)


def _group_sort(key, filters):
    sub, _doctype, day = key
    order = (str(sub).lower() if filters.by_subconto else "", str(day) if filters.by_day else "")
    return order[::-1] if filters.get("_day_first") else order


def _drill(filters, own, corr, side, key, day_range=True):
    sub, _doctype, day = key
    drill = {
        "drill_account_dr": corr if side == "credit" else own,
        "drill_account_cr": own if side == "credit" else corr,
        "drill_from": str(getdate(day)) if day else str(getdate(filters.date_from)),
        "drill_to": str(getdate(day)) if day else str(getdate(filters.date_to)),
    }
    if sub:
        drill["drill_subconto"] = sub
    return drill


def _section(src, account, side, filters, group_filters, organizations, label):
    """(rows, {corr: total}, total) of one section; rows are section header, body, «Разом»."""
    accounts = _with_subaccounts(account)
    data = _section_rows(src, accounts, side, filters, group_filters, organizations)
    by_group = filters.by_subconto or filters.by_day
    title = _(label).format(_account_label(account))
    header = {"corr_account": title, "group_value": title if by_group else None, "is_section": 1, "bold": 1}
    rows = [header]
    corr_totals, total = {}, 0.0
    if by_group:
        grouped = {}
        for (key, corr), amount in data.items():
            grouped.setdefault(key, {})[corr] = amount
        for key in sorted(grouped, key=lambda k: _group_sort(k, filters)):
            amounts = {c: flt(a, 2) for c, a in grouped[key].items() if flt(a, 2)}
            if not amounts:
                continue
            row = {"group_value": _group_label(key, filters), "amount": flt(sum(amounts.values()), 2), "drill_account": account}
            row.update(_drill(filters, account, "", side, key))
            row["drill_side"] = side
            for corr, amount in amounts.items():
                row[f"corr:{corr}"] = amount
                corr_totals[corr] = corr_totals.get(corr, 0.0) + amount
            total += row["amount"]
            rows.append(row)
    else:
        for (key, corr), amount in sorted(data.items(), key=lambda item: item[0][1]):
            amount = flt(amount, 2)
            if not amount:
                continue
            corr_totals[corr] = corr_totals.get(corr, 0.0) + amount
            total += amount
            row = {"corr_account": _account_label(corr) if corr else _("Without correspondent account"), "amount": amount, "drill_account": account}
            row.update(_drill(filters, account, corr, side, key))
            row["drill_side"] = side
            rows.append(row)
    total = flt(total, 2)
    summary = {"is_total": 1, "bold": 1, "amount": total, "drill_account": account, "drill_side": side}
    summary["group_value" if by_group else "corr_account"] = _("Total")
    summary.update({f"corr:{corr}": flt(value, 2) for corr, value in corr_totals.items()} if by_group else {})
    rows.append(summary)
    return rows, corr_totals, total


def _balances(account, filters, group_filters, organizations):
    """(opening, Dr turnover, Cr turnover, closing) of the account with its subaccounts."""
    group = [aq.Group(_with_subaccounts(account), filters=group_filters)]
    first = getdate(filters.date_from)
    opening = sum(
        values["amount"]
        for values in aq.acc_balance(queries.REGISTER, add_days(first, -1), group, organizations=organizations).values()
    )
    dr = cr = 0.0
    for vec in aq.acc_turnover(
        queries.REGISTER, first, add_days(getdate(filters.date_to), 1), group, organizations=organizations
    ).values():
        dr += vec[0]
        cr += vec[1]
    opening, dr, cr = flt(opening, 2), flt(dr, 2), flt(cr, 2)
    return opening, dr, cr, flt(opening + dr - cr, 2)


def _accounts_of(filters):
    if filters.get("account"):
        return [filters.account]
    return list(VARIANTS[filters.get("variant") or VARIANT_MAIN][1])


def _calculate(filters):
    src = aq.Source(queries.REGISTER)
    organizations = list(_as_list(filters.organizations))
    allowed = _allowed_organizations()
    if allowed is not None:
        organizations = [name for name in organizations if name in allowed]
    rows, corr_accounts = [], set()
    by_group = filters.by_subconto or filters.by_day
    for account in _accounts_of(filters):
        group_filters = _group_filters(account, filters)
        sections = []
        for side, label in (("credit", "Journal Order: Credit Turnovers of Account {0}"),
                            ("debit", "Statement: Debit Turnovers of Account {0}")):
            section, corr_totals, _total = _section(src, account, side, filters, group_filters, organizations, label)
            corr_accounts.update(corr_totals)
            sections.append(section)
        opening, dr, cr, closing = _balances(account, filters, group_filters, organizations)
        for section in sections:
            rows.extend(section)
        key = "group_value" if by_group else "corr_account"
        rows.append({key: _("Opening Balance"), "opening": opening, "bold": 1, "drill_account": account})
        rows.append({key: _("Closing Balance"), "closing": closing, "bold": 1, "drill_account": account})
    return rows, sorted(corr_accounts)


def get_report_structure(filters=None):
    """The tab «Структура»: the rows of a section by correspondent account (default), or by the first subconto and / or
    by day (the correspondent accounts are then the columns); no resources (one amount a row)."""
    return structure.declare(
        [("corr_account", "Correspondent Account"), ("subconto", "Subconto"), ("day", "Date")],
        ["corr_account"],
        max_levels=2,
    )


def apply_structure(filters, levels):
    """The levels the user chose replace the grouping flags of the variant; flags given in the filters stay."""
    if not levels or filters.get("_grouping_given"):
        return filters
    filters.by_subconto = int("subconto" in levels)
    filters.by_day = int("day" in levels)
    filters._day_first = int(filters.by_subconto and filters.by_day and levels.index("day") < levels.index("subconto"))
    return filters


def execute(filters=None):
    given = frappe._dict(filters or {})
    explicit = any(int(given.get(key) or 0) for key in ("by_subconto", "by_day"))
    filters = prepare(filters)
    filters._grouping_given = explicit
    report = get_report_structure(filters)
    settings = structure.settings_of(REPORT)
    apply_structure(filters, structure.chosen_levels(report, settings))
    data, corr_accounts = _calculate(filters)
    columns, data = structure.stack(get_columns(filters, corr_accounts), data, report, settings)
    return columns, data


@frappe.whitelist()
def get_drill_filters(filters, own, corr, side, subconto_value=None, date_from=None, date_to=None):
    """Filters of the «Ledger Journal» for an amount: the pair of accounts, the period and the subconto (the same sum)."""
    check_access()
    filters = frappe._dict(frappe.parse_json(filters) if isinstance(filters, str) else filters)
    corr_codes = [corr] if corr else []
    debit, credit = (corr_codes, [own]) if side == "credit" else ([own], corr_codes)
    result = {
        "organizations": _as_list(frappe.parse_json(filters.organizations) if isinstance(filters.organizations, str) and filters.organizations.startswith("[") else filters.organizations),
        "date_from": date_from or str(getdate(filters.date_from)),
        "date_to": date_to or str(getdate(filters.date_to)),
        "account_dr": debit,
        "account_cr": credit,
    }
    if subconto_value:
        result["subconto_value"] = subconto_value
    return result
