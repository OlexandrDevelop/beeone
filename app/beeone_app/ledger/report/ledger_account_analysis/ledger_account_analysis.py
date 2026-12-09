# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""BUH-236: «Ledger Account Analysis» (Аналіз рахунку): parameters, defaults and access (docs/бухоблік/звіт-аналіз-рахунку.md).

BUH-237: the calculation: opening balance, turnover by the corresponding accounts (by periods when asked), closing balance.
"""

import json

import frappe
from frappe import _
from frappe.beeone import accounting_query as aq
from frappe.utils import add_days, add_months, flt, formatdate, get_first_day, get_last_day, getdate, today

from beeone_app.ledger.queries import REGISTER
from beeone_app.ledger.report import bands, structure
from beeone_app.ledger.report.ledger_account_trial_balance.ledger_account_trial_balance import (
    _groups,
    _keeps,
    _main_organization,
    organization_choices,
)
from beeone_app.ledger.report import presentation
from beeone_app.ledger.report.presentation import organization_titles

REPORT = "Ledger Account Analysis"
ROLES = ("Бухгалтер", "Головний бухгалтер", "Керівник", "Адміністратор")

CORR_ACCOUNT = "Рахунок"
CORR_SUBACCOUNT = "Субрахунок"
CORR_LEVELS = (CORR_ACCOUNT, CORR_SUBACCOUNT)
STEP_NONE = "Немає"
STEP_MONTH = "Місяць"
STEP_QUARTER = "Квартал"
PERIOD_STEPS = (STEP_NONE, STEP_MONTH, STEP_QUARTER)

PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
NO_ACCOUNT = "Не вказано рахунок"
NO_ORGANIZATION = "Не вказано організації"
NO_CURRENCY = "Рахунок {0} не веде валютний облік"
ORGANIZATION_NOT_ALLOWED = "Організація {0} не веде бухгалтерський облік або недоступна"
BAD_CORR_LEVEL = "Недопустимий рівень кореспондуючих рахунків: {0}"
BAD_PERIOD_STEP = "Недопустимий крок періоду: {0}"
NO_ACCESS = "Немає доступу до звіту «Аналіз рахунку»"


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


@frappe.whitelist()
def get_organization_choices(txt=""):
    """Organizations with accounting that the user may see."""
    check_access()
    return [{"value": name, "description": ""} for name in organization_choices() if (txt or "").lower() in name.lower()]


def defaults(on_date=None):
    """Default parameter values on the date (the current date when omitted)."""
    day = getdate(on_date or today())
    organization = _main_organization()
    return {
        "date_from": get_first_day(day),
        "date_to": get_last_day(day),
        "organizations": [organization] if organization else [],
        "account": None,
        "subconto_filters": None,
        "currency": None,
        "corr_level": CORR_SUBACCOUNT,
        "period_step": STEP_NONE,
    }


def apply_defaults(filters, on_date=None):
    for key, value in defaults(on_date).items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    return filters


def validate_filters(filters):
    if not filters.get("account"):
        frappe.throw(_(NO_ACCOUNT))
    organizations = filters.get("organizations")
    if isinstance(organizations, str):
        organizations = frappe.parse_json(organizations) if organizations.strip().startswith("[") else [organizations]
    if not organizations:
        frappe.throw(_(NO_ORGANIZATION))
    allowed = organization_choices(getdate(filters.date_to))
    for organization in organizations:
        if organization not in allowed:
            frappe.throw(_(ORGANIZATION_NOT_ALLOWED).format(organization), frappe.PermissionError)
    filters.organizations = list(organizations)
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))
    if filters.corr_level not in CORR_LEVELS:
        frappe.throw(_(BAD_CORR_LEVEL).format(filters.corr_level))
    if filters.period_step not in PERIOD_STEPS:
        frappe.throw(_(BAD_PERIOD_STEP).format(filters.period_step))
    if filters.get("currency") and not _keeps(filters.account, "currency_accounting"):
        frappe.throw(_(NO_CURRENCY).format(filters.account))


VARIANT_BASE = "Аналіз рахунку"
VARIANT_MONTHS = "Аналіз рахунку по місяцях"
VARIANTS = {
    VARIANT_BASE: {"corr_level": CORR_SUBACCOUNT, "period_step": STEP_NONE},
    VARIANT_MONTHS: {"period_step": STEP_MONTH},
}
NO_VARIANT = "Невідомий варіант звіту: {0}"
HEADER = "Аналіз рахунку {0} за {1} – {2}"
OPENING = "Сальдо на початок"
TURNOVER = "Обороти за період"
CLOSING = "Сальдо на кінець"
SIDE_DR = "Д"
SIDE_CR = "К"


def get_report_structure(filters=None):
    """The tab «Структура»: period → correspondent account (the period only when the step of the period is given, as
    the report groups by default); the resources are the turnover and the currency turnover, Dr over Cr."""
    filters = frappe._dict(filters or {})
    by_period = (filters.get("period_step") or STEP_NONE) != STEP_NONE
    return structure.declare(
        [("period", "Period"), ("corr_account", "Correspondent Account"), structure.registrar_dimension()],
        ["period", "corr_account"] if by_period else ["corr_account"],
        resources=[
            ("turnover", bands.STAGE_BANDS["turnover"], [("turnover_dr", "Dr"), ("turnover_cr", "Cr")]),
            ("currency_turnover", "Currency Amount", [("cur_dr", "Dr"), ("cur_cr", "Cr")]),
        ],
    )


def execute(filters=None):
    check_access()
    filters = frappe._dict(filters or {})
    apply_defaults(filters)
    apply_variant(filters)
    validate_filters(filters)
    report = get_report_structure(filters)
    settings = structure.settings_of(REPORT)
    filters._levels = structure.chosen_levels(report, settings)
    columns, data = structure.stack(get_columns(filters), get_data(filters), report, settings, bold=False)
    return columns, data, get_header(filters)


def available_variants():
    return list(VARIANTS)


def apply_variant(filters):
    """The variant sets the grouping it names; the other parameters stay as the user set them."""
    variant = filters.get("variant")
    if not variant:
        return filters
    if variant not in VARIANTS:
        frappe.throw(_(NO_VARIANT).format(variant))
    filters.update(VARIANTS[variant])
    return filters


def get_header(filters):
    """Lines above the report: the title with the account and the period, the organizations, the subconto filters."""
    filters = frappe._dict(filters or {})
    apply_defaults(filters)
    lines = [
        _(HEADER).format(
            filters.get("account"), formatdate(filters.date_from, "dd.mm.yyyy"), formatdate(filters.date_to, "dd.mm.yyyy")
        ),
        "{0}: {1}".format(_("Organizations"), ", ".join(organization_titles(_as_list(filters.organizations)))),
    ]
    selected = _subconto_filters(filters.get("subconto_filters"))
    if selected:
        lines.append(
            "{0}: {1}".format(_("Subconto Filters"), "; ".join(presentation.selection_texts(selected)))
        )
    return lines


def _with_currency(filters):
    return bool(filters.get("currency"))


def get_columns(filters=None):
    filters = filters or {}
    # as in 1C: the balances take both rows of the header, the band «Обороти за період» stands over «Дебет» | «Кредит»
    turnover = bands.stage_band("turnover")
    columns = [
        {"fieldname": "corr_account", "label": _("Correspondent Account"), "fieldtype": "Data", "width": 320},
        {"fieldname": "opening", "label": bands.stage_band("opening"), "fieldtype": "Currency", "precision": 2, "width": 140},
        {"fieldname": "turnover_dr", "label": bands.side_label("dr"), "bo_band": turnover, "fieldtype": "Currency",
         "precision": 2, "width": 140},
        {"fieldname": "turnover_cr", "label": bands.side_label("cr"), "bo_band": turnover, "fieldtype": "Currency",
         "precision": 2, "width": 140},
        {"fieldname": "closing", "label": bands.stage_band("closing"), "fieldtype": "Currency", "precision": 2, "width": 140},
        {"fieldname": "balance_side", "label": _("Balance Side"), "fieldtype": "Data", "width": 60},
    ]
    if _with_currency(filters):
        columns += [
            {"fieldname": f"cur_{side}", "label": bands.side_label(side, "cur"), "bo_band": turnover,
             "fieldtype": "Currency", "precision": 2, "width": 130}
            for side in ("dr", "cr")
        ]
    return columns


def _as_list(value):
    if isinstance(value, str):
        value = value.strip()
        if value.startswith("["):
            return json.loads(value)
        return [part.strip() for part in value.split(",") if part.strip()]
    return [item.get("value") if isinstance(item, dict) else item for item in (value or [])]


def _subconto_filters(raw):
    """{kind: [values]} from a mapping, a JSON text or a table of {kind, value} rows."""
    if isinstance(raw, str):
        raw = json.loads(raw) if raw.strip() else {}
    if isinstance(raw, (list, tuple)):
        rows, raw = raw, {}
        for row in rows:
            kind = row.get("kind") or row.get("subconto_kind")
            if kind and row.get("value"):
                raw.setdefault(kind, []).append(row["value"])
    result = {}
    for kind, values in (raw or {}).items():
        values = [values] if isinstance(values, str) else list(values or [])
        if values:
            result[kind] = values
    return result


def _periods(date_from, date_to, step):
    """[(label, from, to)] inclusive days: calendar months/quarters cut by the period of the report."""
    begin, end = getdate(date_from), getdate(date_to)
    if step == STEP_NONE:
        return [(None, begin, end)]
    months = 1 if step == STEP_MONTH else 3
    result, day = [], begin
    while day <= end:
        first = get_first_day(day)
        if months == 3:
            first = first.replace(month=3 * ((first.month - 1) // 3) + 1)
        last = get_last_day(add_months(first, months - 1))
        stop = min(last, end)
        if months == 1:
            label = formatdate(first, "MM.yyyy")
        else:
            label = "{0} {1} {2}".format((first.month - 1) // 3 + 1, _("quarter"), first.year)
        result.append((label, day, stop))
        day = add_days(stop, 1)
    return result


def _top_account(code, cache):
    """The account of the first level above the (sub)account."""
    if code not in cache:
        parent = frappe.db.get_value("Ledger Account", code, "parent_account")
        cache[code] = _top_account(parent, cache) if parent else code
    return cache[code]


def _corr_turnover(groups, organizations, currency, begin, end):
    """{corr account: [dr, cr, cur dr, cur cr]} of the groups for the days begin..end (inclusive): the platform reader
    of the correspondence plus the currency amounts, read from the same entries."""
    src = aq.Source(REGISTER)
    result = {}
    for group in groups:
        for side, other, index in (("debit", "credit", 0), ("credit", "debit", 1)):
            where = aq.Where()
            where.add(f"{src.date_field} >= %s", begin)
            where.add(f"{src.date_field} < %s", add_days(end, 1))
            cols = src.entry_cols(side)
            aq._common_where(group, where, cols, organizations, currency)
            corr = src.m["account"][other]
            sql = (
                f"SELECT {corr} AS corr, SUM({src.m['amount']}) AS total, SUM({src.m['currency_amount'][side]}) AS cur "
                f"FROM `{src.entries}` WHERE {where.sql()} GROUP BY {corr}"
            )
            for row in frappe.db.sql(sql, where.params, as_dict=True):
                vec = result.setdefault(row["corr"] or "", [0.0, 0.0, 0.0, 0.0])
                vec[index] += flt(row["total"])
                vec[2 + index] += flt(row["cur"])
    return result


def _net(groups, organizations, currency, on_date):
    """Balance of the accounts on the end of the day: debit positive."""
    total = 0.0
    for group in groups:
        if group.slow:
            vec = aq.acc_turnover(REGISTER, None, add_days(getdate(on_date), 1), [group], organizations=organizations, currency=currency)
            total += sum(v[0] - v[1] for v in vec.values())
        else:
            res = aq.acc_balance(REGISTER, getdate(on_date), [group], organizations=organizations, currency=currency)
            total += sum(v["amount"] for v in res.values())
    return flt(total, 2)


def _balance_cells(net):
    return {"balance": flt(abs(net), 2), "balance_side": SIDE_DR if net > 0 else SIDE_CR if net < 0 else ""}


def get_data(filters):
    account = filters.account
    organizations = _as_list(filters.organizations)
    currency = filters.get("currency") or None
    with_currency = bool(currency)
    kind_filters = _subconto_filters(filters.get("subconto_filters"))
    groups = [group for group, _slow in _groups(account, [], kind_filters)]
    begin, end = getdate(filters.date_from), getdate(filters.date_to)
    to_account = filters.corr_level == CORR_ACCOUNT
    top_cache = {}
    titles = {}

    def title(code):
        if code not in titles:
            titles[code] = (frappe.db.get_value("Ledger Account", code, "account_name") if code else "") or ""
        return titles[code]

    levels = structure.registrar_last(filters.get("_levels"))
    by_registrar = bool(levels) and structure.REGISTRAR in levels
    moments = {}

    def turnovers(date_from, date_to):
        """{(corr account, registrar key): [dr, cr, cur dr, cur cr]}; the registrar "" without «Документ-реєстратор»."""
        if not by_registrar:
            return {(corr, ""): vec for corr, vec in _corr_turnover(groups, organizations, currency, date_from, date_to).items()}
        result, found = structure.registrar_turnover(
            groups, date_from, add_days(date_to, 1), organizations, currency, corr=True
        )
        moments.update({k: v for k, v in found.items() if k not in moments or v < moments[k]})
        out = {}
        for (_acc, _lvl, _cur, reg, corr), vec in result.items():
            total = out.setdefault((corr, reg), [0.0] * 4)
            for i, j in enumerate((0, 1, 4, 5)):
                total[i] += vec[j]
        return out

    def corr_rows(date_from, date_to, indent):
        """Corresponding accounts (folded to the account when asked) with the turnover of the period, ordered by code;
        with «Документ-реєстратор» one row per account and document."""
        folded = {}
        for (corr, reg), vec in turnovers(date_from, date_to).items():
            code = _top_account(corr, top_cache) if to_account and corr else corr
            total = folded.setdefault((code, reg), [0.0] * 4)
            for i in range(4):
                total[i] += vec[i]
        rows = []
        for code, reg in sorted(folded):
            dr, cr, cur_dr, cur_cr = (flt(v, 2) for v in folded[(code, reg)])
            if not (dr or cr or cur_dr or cur_cr):
                continue
            row = {
                "corr_account": f"{code} {title(code)}".strip(),
                "corr_code": code,
                "turnover_dr": dr,
                "turnover_cr": cr,
                "indent": indent,
                "drill_date_from": str(date_from),
                "drill_date_to": str(date_to),
            }
            if by_registrar:
                row["registrar"] = reg
            if with_currency:
                row.update(cur_dr=cur_dr, cur_cr=cur_cr)
            rows.append(row)
        return rows

    def totals(rows):
        keys = ("turnover_dr", "turnover_cr") + (("cur_dr", "cur_cr") if with_currency else ())
        return {key: flt(sum(flt(r.get(key)) for r in rows), 2) for key in keys}

    opening = _net(groups, organizations, currency, add_days(begin, -1))
    closing = _net(groups, organizations, currency, end)

    data = [
        {
            "corr_account": _(OPENING), "bold": 1, "indent": 0, "opening": _balance_cells(opening)["balance"],
            "balance_side": _balance_cells(opening)["balance_side"], "drill_card": 1, "drill_date_to": str(add_days(begin, -1)),
        }
    ]
    all_rows = []
    step = filters.period_step
    if levels and "period" in levels and step == STEP_NONE:
        step = STEP_MONTH  # the level «Period» of the tab «Структура» without a step: by months
    periods = _periods(begin, end, step)
    for index, (label, p_from, p_to) in enumerate(periods):
        rows = corr_rows(p_from, p_to, 0 if label is None else 1)
        all_rows += rows
        if levels:
            for row in rows:
                row.update(_period=index, _period_label=label or "")
            continue
        if label is not None:
            data.append({"corr_account": label, "bold": 1, "indent": 0, **totals(rows)})
        data.extend(rows)
    if levels:
        dimensions = {
            "period": (lambda row: row["_period"], lambda row: row["_period_label"]),
            "corr_account": (lambda row: row["corr_code"], lambda row: row["corr_account"]),
        }
        if by_registrar:
            # the documents of the turnover (in their order); a double click opens the document
            reg_titles = structure.registrar_titles({row["registrar"] for row in all_rows})
            reg_order = structure.registrar_order(moments)
            dimensions[structure.REGISTRAR] = (
                lambda row: row["registrar"], lambda row: reg_titles.get(row["registrar"]), lambda row: reg_order(row["registrar"])
            )
        measures = dict.fromkeys(("turnover_dr", "turnover_cr") + (("cur_dr", "cur_cr") if with_currency else ()), "sum")
        grouped = structure.regroup(all_rows, levels, dimensions, measures, label_field="corr_account")
        data.extend(structure.finish_registrars(grouped, (), "corr_account") if by_registrar else grouped)
    data.append({"corr_account": _(TURNOVER), "bold": 1, "indent": 0, **totals(all_rows)})
    data.append(
        {
            "corr_account": _(CLOSING), "bold": 1, "indent": 0, "closing": _balance_cells(closing)["balance"],
            "balance_side": _balance_cells(closing)["balance_side"], "drill_card": 1, "drill_date_to": str(end),
        }
    )
    return data


def _filters_of(filters):
    filters = frappe._dict(json.loads(filters) if isinstance(filters, str) else filters)
    apply_defaults(filters)
    return filters


@frappe.whitelist()
def drill_turnover(filters, corr_account, side="dr", date_from=None, date_to=None):
    """Filters of «Ledger Journal» for a turnover cell: the pair Dr/Cr (``side`` is the side of the analysed account),
    the period of the row and the subconto filters; the journal total equals the number clicked."""
    check_access()
    filters = _filters_of(filters)
    own, other = (filters.account, corr_account) if side == "dr" else (corr_account, filters.account)
    selected = _subconto_filters(filters.get("subconto_filters"))
    result = {
        "date_from": str(getdate(date_from or filters.date_from)),
        "date_to": str(getdate(date_to or filters.date_to)),
        "organizations": _as_list(filters.organizations),
        "account_dr": own,
        "account_cr": other,
    }
    if selected:
        result["subconto_filters"] = json.dumps(selected, ensure_ascii=False)
    return result


@frappe.whitelist()
def drill_card(filters, date_from=None, date_to=None):
    """Filters of «Ledger Account Card» for a balance row: the account, the period and the subconto filters."""
    check_access()
    filters = _filters_of(filters)
    return {
        "date_from": str(getdate(date_from or filters.date_from)),
        "date_to": str(getdate(date_to or filters.date_to)),
        "organization": (_as_list(filters.organizations) or [None])[0],
        "account": filters.account,
        "subconto_filters": json.dumps(_subconto_filters(filters.get("subconto_filters")), ensure_ascii=False),
        "currency": filters.get("currency") or None,
    }


@frappe.whitelist()
def check_correctness(filters):
    """closing = opening + Σ turnover_dr − Σ turnover_cr; Σ turnover_dr against the trial balance (no subconto filters)."""
    from beeone_app.ledger.report.ledger_trial_balance import ledger_trial_balance as osv

    check_access()
    filters = _filters_of(filters)
    apply_variant(filters)
    validate_filters(filters)
    data = get_data(filters)
    sign = lambda row, key: flt(row.get(key)) * (-1 if row.get("balance_side") == SIDE_CR else 1)  # noqa: E731
    opening, closing = sign(data[0], "opening"), sign(data[-1], "closing")
    turnover = data[-2]
    result = {
        "opening": opening,
        "closing": closing,
        "turnover_dr": flt(turnover.get("turnover_dr"), 2),
        "turnover_cr": flt(turnover.get("turnover_cr"), 2),
        "closing_ok": abs(closing - (opening + flt(turnover.get("turnover_dr")) - flt(turnover.get("turnover_cr")))) <= 0.005,
    }
    osv_rows = osv.data(
        frappe._dict(
            date_from=filters.date_from, date_to=filters.date_to, organizations=_as_list(filters.organizations),
            detail_level="Рахунки", expanded_balance=0, off_balance=0, by_currency=0, with_quantity=0,
            accounts=[filters.account], hide_empty=0, department=None,
        )
    )
    osv_row = next((row for row in osv_rows if not row.get("indent") and not row.get("bold")), {})
    result["osv_turnover_dr"] = flt(osv_row.get("turnover_dr"), 2)
    result["osv_turnover_cr"] = flt(osv_row.get("turnover_cr"), 2)
    return result
