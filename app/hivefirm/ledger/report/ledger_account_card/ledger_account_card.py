"""Script Report «Ledger Account Card» (BUH-011): parameters and access; BUH-135: entry rows, running balance, totals.

Quantity/currency columns belong to BUH-136, the variants and checks to BUH-137.
"""

import json

import frappe
from frappe import _
from frappe.beeone import accounting_query as aq
from frappe.desk.search import get_link_title
from frappe.utils import add_days, flt, formatdate, get_first_day, get_last_day, getdate, nowdate

SIDES = ("debit", "credit", "both")
DEFAULT_LIMIT = 5000
ROLES = ("Бухгалтер", "Керівник")

REGISTER = "Ledger Entry"
SLOTS = (1, 2, 3)
# (side of the account, side of the correspondent) as the column suffixes of the register
SIDE_COLUMNS = {"debit": ("dr", "cr"), "credit": ("cr", "dr")}
ENTRY_FIELDS = (
    "name", "registrar_type", "registrar", "line_no", "posting_date", "posting_time",
    "account_dr", "account_cr", "currency_dr", "currency_cr", "amount", "content",
    *(f"subconto_{side}_{i}" for side in ("dr", "cr") for i in SLOTS),
    *(f"subconto_{side}_doctype_{i}" for side in ("dr", "cr") for i in SLOTS),
)

TRUNCATED = "Показано перші {0} проводок; звузьте період або відбори"
OPENING = "Сальдо на початок"
TURNOVER = "Обороти за період"
CLOSING = "Сальдо на кінець"
REGISTRAR_TEXT = "{0} {1} від {2}"


def execute(filters=None):
    filters = frappe._dict(filters or {})
    check_access()
    apply_defaults(filters)
    validate_filters(filters)
    data, truncated = get_data(filters)
    message = _(TRUNCATED).format(int(filters.limit)) if truncated else None
    return get_columns(), data, message


def check_access():
    if frappe.session.user == "Administrator":
        return
    if not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_("Not permitted"), frappe.PermissionError)


def apply_defaults(filters):
    today = getdate(nowdate())
    filters.setdefault("date_from", get_first_day(today))
    filters.setdefault("date_to", get_last_day(today))
    if not filters.get("side"):
        filters.side = "both"
    if not filters.get("limit"):
        filters.limit = DEFAULT_LIMIT


def validate_filters(filters):
    if not filters.get("account"):
        frappe.throw(_("Account is not specified"))
    if isinstance(filters.get("organization"), (list, tuple, set)):
        frappe.throw(_("Specify a single organization"))
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_("Period From must not be after Period To"))
    if filters.side not in SIDES:
        frappe.throw(_("Invalid side: {0}").format(filters.side))
    if int(filters.limit) <= 0:
        frappe.throw(_("Row limit must be positive"))


def get_columns():
    return [
        {"fieldname": "posting_date", "label": _("Date"), "fieldtype": "Date", "width": 100},
        {"fieldname": "registrar", "label": _("Document"), "fieldtype": "Data", "width": 240},
        {"fieldname": "content", "label": _("Operation"), "fieldtype": "Data", "width": 200},
        {"fieldname": "own_subconto", "label": _("Account Subconto"), "fieldtype": "Data", "width": 200},
        {"fieldname": "corr_account", "label": _("Correspondent Account"), "fieldtype": "Data", "width": 120},
        {"fieldname": "corr_subconto", "label": _("Correspondent Subconto"), "fieldtype": "Data", "width": 200},
        {"fieldname": "debit", "label": _("Debit"), "fieldtype": "Currency", "width": 120},
        {"fieldname": "credit", "label": _("Credit"), "fieldtype": "Currency", "width": 120},
        {"fieldname": "running_balance", "label": _("Balance"), "fieldtype": "Data", "width": 140},
    ]


def _organization(filters):
    if filters.get("organization"):
        return filters.organization
    from hivefirm.company.settings import get_setting

    return frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization") or get_setting(
        "default_organization"
    )


def _with_subaccounts(account):
    """The account and all its subaccounts (the chart is a plain parent tree, not a nested set)."""
    result, level = [account], [account]
    while level:
        level = frappe.get_all("Ledger Account", filters={"parent_account": ["in", level]}, pluck="name")
        result.extend(name for name in level if name not in result)
    return result


def _subconto_filters(value):
    """[(kind, [values])] from a table (rows with kind/value) or a {kind: value} mapping."""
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


def _side_where(filters, organization, accounts, side, with_corr, date_from=None, date_to=None):
    """SQL conditions of the entries where the account stands on `side`; the filters apply to that side."""
    own, other = SIDE_COLUMNS[side]
    where, params = ["organization = %s"], [organization]
    where.append(f"account_{own} IN ({', '.join(['%s'] * len(accounts))})")
    params.extend(accounts)
    if date_from is not None:
        where.append("posting_date >= %s")
        params.append(getdate(date_from))
    if date_to is not None:
        where.append("posting_date < %s")
        params.append(add_days(getdate(date_to), 1))
    if filters.get("currency"):
        where.append(f"currency_{own} = %s")
        params.append(filters.currency)
    for kind, values in _subconto_filters(filters.get("subconto_filters")):
        slots = []
        for i in SLOTS:
            slots.append(f"(subconto_{own}_kind_{i} = %s AND subconto_{own}_{i} IN ({', '.join(['%s'] * len(values))}))")
            params.extend([kind, *values])
        where.append(f"({' OR '.join(slots)})")
    if with_corr and filters.get("corr_account"):
        corr = _with_subaccounts(filters.corr_account)
        where.append(f"account_{other} IN ({', '.join(['%s'] * len(corr))})")
        params.extend(corr)
    return " AND ".join(where), params


def _read_side(filters, organization, accounts, side, limit):
    where, params = _side_where(
        filters, organization, accounts, side, True, filters.date_from, filters.date_to
    )
    columns = ", ".join(f"`{f}`" for f in ENTRY_FIELDS)
    return frappe.db.sql(
        f"SELECT {columns} FROM `tab{REGISTER}` WHERE {where} "
        "ORDER BY posting_date ASC, posting_time ASC, registrar ASC, line_no ASC, name ASC LIMIT %s",
        [*params, limit + 1],
        as_dict=True,
    )


def _side_sum(filters, organization, accounts, side, with_corr, date_from=None, date_to=None):
    where, params = _side_where(filters, organization, accounts, side, with_corr, date_from, date_to)
    return flt(frappe.db.sql(f"SELECT SUM(amount) FROM `tab{REGISTER}` WHERE {where}", params)[0][0])


def _opening_balance(filters, organization, accounts):
    """Debit minus credit at the end of date_from - 1 with the same account, subconto and currency selections."""
    day = add_days(getdate(filters.date_from), -1)
    if not _subconto_filters(filters.get("subconto_filters")) and not filters.get("currency"):
        result = aq.acc_balance(REGISTER, day, [aq.Group(accounts)], organizations=[organization])
        return sum(values["amount"] for values in result.values())
    end = add_days(getdate(filters.date_from), -1)
    return _side_sum(filters, organization, accounts, "debit", False, None, end) - _side_sum(
        filters, organization, accounts, "credit", False, None, end
    )


def _subconto_text(row, side):
    parts = []
    for i in SLOTS:
        value = row.get(f"subconto_{side}_{i}")
        if not value:
            continue
        doctype = row.get(f"subconto_{side}_doctype_{i}")
        parts.append((get_link_title(doctype, value) if doctype else None) or value)
    return "; ".join(parts)


def _registrar_text(row):
    if not row.get("registrar"):
        return ""
    return _(REGISTRAR_TEXT).format(
        _(row.registrar_type), row.registrar, formatdate(row.posting_date, "dd.mm.yyyy")
    )


def format_balance(value):
    """«1000,00 Д» / «150,00 К»; the zero balance has no mark."""
    value = flt(value, 2)
    mark = " Д" if value > 0 else " К" if value < 0 else ""
    return f"{abs(value):.2f}".replace(".", ",") + mark


def _line(row, side):
    own, other = SIDE_COLUMNS[side]
    amount = flt(row.amount)
    return frappe._dict(
        posting_date=row.posting_date,
        registrar=_registrar_text(row),
        registrar_type=row.registrar_type,
        registrar_name=row.registrar,
        content=row.content,
        own_subconto=_subconto_text(row, own),
        corr_account=row.get(f"account_{other}"),
        corr_subconto=_subconto_text(row, other),
        debit=amount if side == "debit" else 0.0,
        credit=amount if side == "credit" else 0.0,
        _key=(row.posting_date, row.posting_time, row.registrar or "", row.line_no or 0, row.name, side != "debit"),
    )


def get_data(filters):
    """Rows of the card and the flag of truncation by the row limit."""
    organization = _organization(filters)
    accounts = _with_subaccounts(filters.account)
    limit = int(filters.limit)
    sides = ("debit", "credit") if filters.side == "both" else (filters.side,)

    lines = []
    for side in sides:
        lines.extend(_line(row, side) for row in _read_side(filters, organization, accounts, side, limit))
    lines.sort(key=lambda line: line._key)
    truncated = len(lines) > limit
    lines = lines[:limit]

    opening = flt(_opening_balance(filters, organization, accounts), 2)
    balance = opening
    for line in lines:
        balance = flt(balance + flt(line.debit) - flt(line.credit), 2)
        line.running_balance = format_balance(balance)
        del line["_key"]

    if truncated:
        # the totals cover the whole period, not only the shown rows
        debit = _side_sum(filters, organization, accounts, "debit", True, filters.date_from, filters.date_to) if "debit" in sides else 0.0
        credit = _side_sum(filters, organization, accounts, "credit", True, filters.date_from, filters.date_to) if "credit" in sides else 0.0
    else:
        debit = sum(flt(line.debit) for line in lines)
        credit = sum(flt(line.credit) for line in lines)
    closing = flt(opening + debit - credit, 2)

    data = [frappe._dict(registrar=_(OPENING), running_balance=format_balance(opening))]
    data.extend(lines)
    data.append(frappe._dict(registrar=_(TURNOVER), debit=flt(debit, 2), credit=flt(credit, 2)))
    data.append(frappe._dict(registrar=_(CLOSING), running_balance=format_balance(closing)))
    return data, truncated
