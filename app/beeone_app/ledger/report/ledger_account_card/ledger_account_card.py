"""Script Report «Ledger Account Card» (BUH-011): parameters and access; BUH-135: entry rows, running balance, totals.

BUH-136: quantity and currency columns. BUH-137: the daily-totals variant, drill-down, header, red marks, checks.
"""

import json

import frappe
from frappe import _
from frappe.beeone import accounting_query as aq
from frappe.utils import add_days, flt, formatdate, get_first_day, get_last_day, getdate, nowdate

from beeone_app.ledger.report import bands, presentation, structure

REPORT = "Ledger Account Card"
SIDES = ("debit", "credit", "both")
VARIANTS = ("card", "daily")
DEFAULT_LIMIT = 5000
ROLES = ("Бухгалтер", "Керівник")

REGISTER = "Ledger Entry"
SLOTS = (1, 2, 3)
# (side of the account, side of the correspondent) as the column suffixes of the register
SIDE_COLUMNS = {"debit": ("dr", "cr"), "credit": ("cr", "dr")}
ENTRY_FIELDS = (
    "name", "registrar_type", "registrar", "line_no", "posting_date", "posting_time",
    "account_dr", "account_cr", "currency_dr", "currency_cr", "amount", "content",
    "qty_dr", "qty_cr", "currency_amount_dr", "currency_amount_cr",
    *(f"subconto_{side}_{i}" for side in ("dr", "cr") for i in SLOTS),
    *(f"subconto_{side}_doctype_{i}" for side in ("dr", "cr") for i in SLOTS),
)

TRUNCATED = "Показано перші {0} проводок; звузьте період або відбори"
OPENING = "Сальдо на початок"
TURNOVER = "Обороти за період"
CLOSING = "Сальдо на кінець"
DAY_TURNOVER = "Обороти за {0}"
HEADER = "Картка рахунку {0} за {1} – {2}"
ORGANIZATION_LINE = "Організація: {0}"
SELECTIONS_LINE = "Відбори: {0}"
REGISTRAR_TEXT = "{0} {1} від {2}"


# the tab «Структура»: the levels above the entries (the entries go in date order by default) and the resources Dr / Cr
DIMENSIONS = (
    ("day", "Date"),
    ("document", "Document"),
    ("corr_account", "Correspondent Account"),
    ("own_subconto", "Account Subconto"),
)
RESOURCES = (
    ("amount_turnover", "Amount", (("debit", "Debit"), ("credit", "Credit"))),
    ("qty_turnover", "Quantity", (("qty_dr", "Quantity Debit"), ("qty_cr", "Quantity Credit"))),
    ("cur_turnover", "Currency Amount", (("cur_dr", "Currency Debit"), ("cur_cr", "Currency Credit"))),
)
MEASURES = dict.fromkeys(("debit", "credit", "qty_dr", "qty_cr", "cur_dr", "cur_cr"), "sum")


def get_report_structure(filters=None):
    """The tab «Структура»: the entries by date (default) or under the levels the user chooses; Dr over Cr."""
    return structure.declare(DIMENSIONS, ["day"], RESOURCES)


def execute(filters=None):
    filters = frappe._dict(filters or {})
    check_access()
    apply_defaults(filters)
    if not filters.get("account"):
        return get_columns(filters), [], []
    validate_filters(filters)
    structure.check_indicators(filters, _on(filters.get("with_quantity")), bool(filters.get("currency")))
    report = get_report_structure(filters)
    settings = structure.settings_of(REPORT)
    filters._levels = structure.chosen_levels(report, settings)
    data, truncated = get_data(filters)
    message = get_header(filters)
    if truncated:
        message.append(_(TRUNCATED).format(int(filters.limit)))
    columns, data = structure.stack(get_columns(filters), data, report, settings, bold=False)
    return columns, data, message


def _regroup(lines, levels):
    """The entries under the levels the user chose, with the turnovers of every group."""
    dimensions = {
        "day": (lambda r: r.posting_date, lambda r: formatdate(r.posting_date, "dd.mm.yyyy")),
        "document": (lambda r: r.registrar_name or "", lambda r: r.registrar or ""),
        "corr_account": (lambda r: r.corr_account or "", lambda r: r.corr_account or ""),
        "own_subconto": (lambda r: r.own_subconto or "", lambda r: r.own_subconto or ""),
    }
    rows = structure.regroup(lines, levels, dimensions, MEASURES, label_field="registrar", detail=True)
    return [frappe._dict(row) for row in rows]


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
    if not filters.get("variant"):
        filters.variant = "card"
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
    if filters.variant not in VARIANTS:
        frappe.throw(_("Invalid variant: {0}").format(filters.variant))
    if int(filters.limit) <= 0:
        frappe.throw(_("Row limit must be positive"))
    if filters.get("currency") and not _keeps(filters.account, "currency_accounting"):
        frappe.throw(_("Account {0} does not keep currency records").format(filters.account))
    if filters.get("with_quantity") in (None, ""):
        filters.with_quantity = _keeps(filters.account, "quantity_accounting")


def _keeps(account, flag):
    """The account or one of its subaccounts keeps quantity/currency records."""
    return bool(
        frappe.get_all("Ledger Account", filters={"name": ["in", _with_subaccounts(account)], flag: 1}, limit=1)
    )


def get_columns(filters=None):
    """As in 1C: «Період», «Документ», «Операція», «Аналітика Дт», «Аналітика Кт» take both rows of the header; the
    band «Дебет» stands over «Рахунок» (the debit account of the entry) and «Сума» (the amount when the account is
    in the debit), and the quantity and the currency amount of the debit; the band «Кредит» likewise; «Поточне
    сальдо» (a band over «Сума», «Кількість», «Валютна сума» when more than one of them is shown). «Сума» off: no
    «Сума» under «Дебет» / «Кредит» and in «Поточне сальдо»."""
    filters = filters or {}
    with_qty, with_cur = _on(filters.get("with_quantity")), bool(filters.get("currency"))
    with_amount = structure.with_amount(filters)
    columns = [
        {"fieldname": "posting_date", "label": _("Період"), "fieldtype": "Date", "width": 100},
        {"fieldname": "registrar", "label": _("Document"), "fieldtype": "Data", "width": 240},
        {"fieldname": "content", "label": _("Operation"), "fieldtype": "Data", "width": 200},
        {"fieldname": "analytics_dr", "label": _("Аналітика Дт"), "fieldtype": "Data", "width": 200},
        {"fieldname": "analytics_cr", "label": _("Аналітика Кт"), "fieldtype": "Data", "width": 200},
    ]
    for side, amount in (("dr", "debit"), ("cr", "credit")):
        band = bands.side_label(side)
        columns.append(
            {"fieldname": f"account_{side}", "label": _("Account"), "bo_band": band, "fieldtype": "Data", "width": 80}
        )
        if with_amount:
            columns.append({"fieldname": amount, "label": _("Amount"), "bo_band": band, "fieldtype": "Currency", "width": 120})
        if with_qty:
            columns.append({"fieldname": f"qty_{side}", "label": _("Quantity"), "bo_band": band, "fieldtype": "Float",
                            "precision": 3, "width": 110})
        if with_cur:
            columns.append({"fieldname": f"cur_{side}", "label": _("Currency Amount"), "bo_band": band,
                            "fieldtype": "Currency", "precision": 2, "width": 120})
    balance = _(bands.CURRENT_BALANCE)
    running = [
        {"fieldname": fieldname, "label": _(label), "fieldtype": "Data", "width": width}
        for fieldname, label, width, on in (
            ("running_balance", "Amount", 140, with_amount),
            ("running_qty", "Quantity", 130, with_qty),
            ("running_cur", "Currency Amount", 140, with_cur),
        )
        if on
    ]
    if len(running) == 1:
        return columns + [{**running[0], "label": balance}]  # one indicator: «Поточне сальдо» takes both rows
    return columns + [{**column, "bo_band": balance} for column in running]


def _on(value):
    return value not in (None, "", 0, "0", False)


def _organization(filters):
    if filters.get("organization"):
        return filters.organization
    from beeone_app.company.settings import get_setting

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
    own = SIDE_COLUMNS[side][0]
    row = frappe.db.sql(
        f"SELECT SUM(amount), SUM(qty_{own}), SUM(currency_amount_{own}) FROM `tab{REGISTER}` WHERE {where}",
        params,
    )[0]
    return [flt(value) for value in row]


def _opening_balance(filters, organization, accounts):
    """[amount, quantity, currency amount] (debit minus credit) at the end of date_from - 1 with the same selections."""
    day = add_days(getdate(filters.date_from), -1)
    if not _subconto_filters(filters.get("subconto_filters")) and not filters.get("currency"):
        result = aq.acc_balance(REGISTER, day, [aq.Group(accounts)], organizations=[organization])
        return [sum(values[key] for values in result.values()) for key in ("amount", "quantity", "currency_amount")]
    debit = _side_sum(filters, organization, accounts, "debit", False, None, day)
    credit = _side_sum(filters, organization, accounts, "credit", False, None, day)
    return [d - c for d, c in zip(debit, credit)]


def _registrar_text(row):
    if not row.get("registrar"):
        return ""
    return _(REGISTRAR_TEXT).format(
        _(row.registrar_type), row.registrar, formatdate(row.posting_date, "dd.mm.yyyy")
    )


def format_balance(value, precision=2):
    """«1000,00 Д» / «150,00 К»; the zero balance has no mark."""
    value = flt(value, precision)
    mark = " Д" if value > 0 else " К" if value < 0 else ""
    return f"{abs(value):.{precision}f}".replace(".", ",") + mark


def _line(row, side, subconto_text):
    own, other = SIDE_COLUMNS[side]
    amount = flt(row.amount)
    return frappe._dict(
        posting_date=row.posting_date,
        registrar=_registrar_text(row),
        registrar_type=row.registrar_type,
        registrar_name=row.registrar,
        content=row.content,
        own_subconto=subconto_text(row, own),
        corr_account=row.get(f"account_{other}"),
        corr_subconto=subconto_text(row, other),
        # the entry as 1C shows it in the card: the accounts and the analytics of its debit and credit
        account_dr=row.account_dr,
        account_cr=row.account_cr,
        analytics_dr=subconto_text(row, "dr"),
        analytics_cr=subconto_text(row, "cr"),
        debit=amount if side == "debit" else 0.0,
        credit=amount if side == "credit" else 0.0,
        qty_dr=flt(row.qty_dr) if side == "debit" else 0.0,
        qty_cr=flt(row.qty_cr) if side == "credit" else 0.0,
        cur_dr=flt(row.currency_amount_dr) if side == "debit" else 0.0,
        cur_cr=flt(row.currency_amount_cr) if side == "credit" else 0.0,
        red_debit=flt(amount) < 0 and side == "debit",
        red_credit=flt(amount) < 0 and side == "credit",
        _key=(row.posting_date, str(row.posting_time or ""), row.registrar or "", row.line_no or 0, row.name, side != "debit"),
    )


def get_data(filters):
    """Rows of the card and the flag of truncation by the row limit."""
    organization = _organization(filters)
    accounts = _with_subaccounts(filters.account)
    limit = int(filters.limit)
    sides = ("debit", "credit") if filters.side == "both" else (filters.side,)

    lines = []
    for side in sides:
        rows = _read_side(filters, organization, accounts, side, limit)
        subconto_text = presentation.entry_texts(rows)  # documents «… від …», catalogs by their title
        lines.extend(_line(row, side, subconto_text) for row in rows)
    lines.sort(key=lambda line: line._key)
    truncated = len(lines) > limit
    lines = lines[:limit]

    with_qty, with_cur = _on(filters.get("with_quantity")), bool(filters.get("currency"))
    opening = [flt(value, 2) for value in _opening_balance(filters, organization, accounts)]
    opening[1] = flt(opening[1], 3)
    red = _red_side(filters.account)
    balance = list(opening)
    for line in lines:
        balance[0] = flt(balance[0] + flt(line.debit) - flt(line.credit), 2)
        balance[1] = flt(balance[1] + flt(line.qty_dr) - flt(line.qty_cr), 3)
        balance[2] = flt(balance[2] + flt(line.cur_dr) - flt(line.cur_cr), 2)
        line.running_balance = format_balance(balance[0])
        line.running_qty = format_balance(balance[1], 3)
        line.running_cur = format_balance(balance[2])
        line.red_balance = _is_red(balance[0], red)
        del line["_key"]

    if truncated:
        # the totals cover the whole period, not only the shown rows
        zero = [0.0, 0.0, 0.0]
        dr = _side_sum(filters, organization, accounts, "debit", True, filters.date_from, filters.date_to) if "debit" in sides else zero
        cr = _side_sum(filters, organization, accounts, "credit", True, filters.date_from, filters.date_to) if "credit" in sides else zero
        debit, credit, qty_dr, qty_cr, cur_dr, cur_cr = dr[0], cr[0], dr[1], cr[1], dr[2], cr[2]
    else:
        debit = sum(flt(line.debit) for line in lines)
        credit = sum(flt(line.credit) for line in lines)
        qty_dr = sum(flt(line.qty_dr) for line in lines)
        qty_cr = sum(flt(line.qty_cr) for line in lines)
        cur_dr = sum(flt(line.cur_dr) for line in lines)
        cur_cr = sum(flt(line.cur_cr) for line in lines)
    closing = [
        flt(opening[0] + debit - credit, 2),
        flt(opening[1] + qty_dr - qty_cr, 3),
        flt(opening[2] + cur_dr - cur_cr, 2),
    ]

    data = [_balance_row(OPENING, opening, red)]
    if filters.get("_levels"):
        data.extend(_regroup(lines, filters._levels))
    else:
        data.extend(_by_days(lines, red) if filters.variant == "daily" else lines)
    data.append(
        frappe._dict(
            registrar=_(TURNOVER), debit=flt(debit, 2), credit=flt(credit, 2),
            qty_dr=flt(qty_dr, 3), qty_cr=flt(qty_cr, 3), cur_dr=flt(cur_dr, 2), cur_cr=flt(cur_cr, 2),
        )
    )
    data.append(_balance_row(CLOSING, closing, red))
    return data, truncated


def _red_side(account):
    """The sign of the balance that is opposite to the kind of the account: active - credit, passive - debit."""
    kind = frappe.db.get_value("Ledger Account", account, "account_kind")
    return -1 if kind == "active" else 1 if kind == "passive" else 0


def _is_red(value, red):
    value = flt(value, 2)
    return bool(red) and value != 0 and (value > 0) == (red > 0)


def _by_days(lines, red):
    """The lines with a row of the day turnovers (and the balance at the end of the day) after each date."""
    result, day = [], []

    def close():
        if not day:
            return
        last = day[-1]
        result.extend(day)
        result.append(
            frappe._dict(
                posting_date=last.posting_date,
                registrar=_(DAY_TURNOVER).format(formatdate(last.posting_date, "dd.mm.yyyy")),
                debit=flt(sum(flt(x.debit) for x in day), 2), credit=flt(sum(flt(x.credit) for x in day), 2),
                qty_dr=flt(sum(flt(x.qty_dr) for x in day), 3), qty_cr=flt(sum(flt(x.qty_cr) for x in day), 3),
                cur_dr=flt(sum(flt(x.cur_dr) for x in day), 2), cur_cr=flt(sum(flt(x.cur_cr) for x in day), 2),
                running_balance=last.running_balance, running_qty=last.running_qty, running_cur=last.running_cur,
                red_balance=last.red_balance, is_day_total=1,
            )
        )
        day.clear()

    for line in lines:
        if day and day[-1].posting_date != line.posting_date:
            close()
        day.append(line)
    close()
    return result


def get_header(filters):
    """Lines above the card: title with the period, the organization and the selections."""
    filters = frappe._dict(filters or {})
    apply_defaults(filters)
    lines = [
        _(HEADER).format(
            filters.get("account"), formatdate(filters.date_from, "dd.mm.yyyy"), formatdate(filters.date_to, "dd.mm.yyyy")
        ),
        _(ORGANIZATION_LINE).format(presentation.organization_titles([_organization(filters)])[0]),
    ]
    selections = presentation.selection_texts(_subconto_filters(filters.get("subconto_filters")))
    for label, key in (("Currency", "currency"), ("Correspondent Account", "corr_account")):
        if filters.get(key):
            selections.append(f"{_(label)}: {filters.get(key)}")
    if filters.side != "both":
        selections.append(f"{_('Side')}: {_(filters.side)}")
    if selections:
        lines.append(_(SELECTIONS_LINE).format("; ".join(selections)))
    return lines


@frappe.whitelist()
def drill_registrar(registrar_type, registrar):
    """The document of the entry: its DocType and name."""
    if not frappe.has_permission(registrar_type, "read", registrar):
        frappe.throw(_("Not permitted"), frappe.PermissionError)
    return {"doctype": registrar_type, "name": registrar}


@frappe.whitelist()
def drill_corr_account(filters, corr_account):
    """Filters of the card of the correspondent account for the same period, organization and selections."""
    check_access()
    filters = frappe._dict(json.loads(filters) if isinstance(filters, str) else filters)
    apply_defaults(filters)
    return {
        "date_from": str(getdate(filters.date_from)),
        "date_to": str(getdate(filters.date_to)),
        "organization": _organization(filters),
        "account": corr_account,
        "side": "both",
        "variant": filters.variant,
        "limit": int(filters.limit),
    }


@frappe.whitelist()
def check_against_osv(filters):
    """Closing balance and turnovers of the card and of the account trial balance (they must be equal)."""
    from beeone_app.ledger.report.ledger_account_trial_balance import ledger_account_trial_balance as osv

    check_access()
    filters = frappe._dict(json.loads(filters) if isinstance(filters, str) else filters)
    apply_defaults(filters)
    validate_filters(filters)
    data, _truncated = get_data(filters)
    card = data[-2]
    osv_filters = frappe._dict(
        date_from=filters.date_from, date_to=filters.date_to, account=filters.account,
        organizations=[_organization(filters)], levels=[osv.LEVEL_SUBACCOUNTS],
        subconto_filters=dict(_subconto_filters(filters.get("subconto_filters"))), currency=filters.get("currency"),
    )
    rows = [row for row in osv.get_data(osv_filters) if not row.get("indent")]
    closing = sum(flt(r["closing_dr"]) - flt(r["closing_cr"]) for r in rows)
    return {
        "card_debit": card.debit, "card_credit": card.credit,
        "card_closing": data[-1].running_balance,
        "osv_debit": flt(sum(flt(r["turnover_dr"]) for r in rows), 2),
        "osv_credit": flt(sum(flt(r["turnover_cr"]) for r in rows), 2),
        "osv_closing": format_balance(closing),
    }


def _balance_row(title, values, red=0):
    return frappe._dict(
        red_balance=_is_red(values[0], red),
        registrar=_(title),
        running_balance=format_balance(values[0]),
        running_qty=format_balance(values[1], 3),
        running_cur=format_balance(values[2]),
    )
