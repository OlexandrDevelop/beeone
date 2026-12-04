# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-238, BUH-239: Script Report «Ledger Account Turnover» (Обороти рахунку): parameters, defaults, checks, access and the calculation.

Source of truth: docs/бухоблік/звіт-обороти-рахунку.md. BUH-239 gives the rows by periods, the columns, the correspondence, the variants, the header and the drill-down.
"""

import json

import frappe
from frappe.beeone import accounting_query as aq
from frappe import _
from frappe.utils import add_days, add_months, date_diff, flt, formatdate, get_first_day, get_last_day, getdate, today

from beeone_app.ledger.policy import organizations_with_ledger
from beeone_app.ledger.queries import REGISTER
from beeone_app.ledger.report import structure
from beeone_app.ledger.report.ledger_account_trial_balance import ledger_account_trial_balance as osv
from beeone_app.ledger.report.presentation import organization_titles

REPORT = "Ledger Account Turnover"
ROLES = ("Бухгалтер", "Головний бухгалтер", "Керівник", "Адміністратор")

STEP_DAY = "День"
STEP_WEEK = "Тиждень"
STEP_MONTH = "Місяць"
STEP_QUARTER = "Квартал"
STEP_YEAR = "Рік"
PERIOD_STEPS = (STEP_DAY, STEP_WEEK, STEP_MONTH, STEP_QUARTER, STEP_YEAR)
MAX_DAY_SPAN = 366

PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
DAY_LIMIT = "Для періодичності „День“ виберіть період до року"
NO_ACCOUNT = "Не вказано рахунок"
NO_ORGANIZATION = "Не вказано організації"
NO_LEDGER = "Організація {0} не веде бухгалтерський облік або недоступна"
NO_STEP = "Невідома періодичність: {0}"
VARIANT_MONTHS = "По місяцях"
VARIANT_DAYS = "По днях"
VARIANT_CORR = "З кореспонденцією"
VARIANTS = (VARIANT_MONTHS, VARIANT_DAYS, VARIANT_CORR)
NO_VARIANT = "Невідомий варіант звіту: {0}"
HEADER = "Обороти рахунку {0} за {1} – {2}"
MONTHS = (
    "січень", "лютий", "березень", "квітень", "травень", "червень",
    "липень", "серпень", "вересень", "жовтень", "листопад", "грудень",
)
QUARTERS = ("I", "II", "III", "IV")
NO_ACCESS = "Немає доступу до звіту «Обороти рахунку»"


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


def organization_choices(on_date=None):
    """Organizations with accounting on the date that the user may see (as in BUH-012)."""
    return osv.organization_choices(on_date)


@frappe.whitelist()
def get_organization_choices(txt=""):
    check_access()
    return [{"value": name, "description": ""} for name in organization_choices() if txt.lower() in name.lower()]


def defaults(on_date=None):
    """Default parameter values on the date (the current date when omitted)."""
    day = getdate(on_date or today())
    organization = osv._main_organization()
    return {
        "date_from": getdate(f"{day.year}-01-01"),
        "date_to": get_last_day(day),
        "organizations": [organization] if organization else [],
        "account": None,
        "period_step": STEP_MONTH,
        "subconto_filters": None,
        "currency": None,
        "by_corr": 0,
    }


def prepare_filters(filters):
    """Filters with the defaults and the list of organizations normalised."""
    filters = frappe._dict(filters or {})
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    if isinstance(filters.organizations, str):
        raw = filters.organizations.strip()
        filters.organizations = json.loads(raw) if raw.startswith("[") else [raw]
    return filters


def validate_filters(filters):
    if not filters.get("account"):
        frappe.throw(_(NO_ACCOUNT))
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))
    if filters.period_step not in PERIOD_STEPS:
        frappe.throw(_(NO_STEP).format(filters.period_step))
    if filters.period_step == STEP_DAY and date_diff(filters.date_to, filters.date_from) + 1 > MAX_DAY_SPAN:
        frappe.throw(_(DAY_LIMIT))
    if not filters.get("organizations"):
        frappe.throw(_(NO_ORGANIZATION))
    allowed = set(organization_choices(filters.date_to))
    for organization in filters.organizations:
        if organization not in allowed:
            frappe.throw(_(NO_LEDGER).format(organization))


def execute(filters=None):
    check_access()
    filters = prepare_filters(filters)
    validate_filters(filters)
    return get_columns(filters), get_data(filters)


def apply_variant(filters):
    """Set the step and the correspondence of the chosen variant; without a variant the parameters stay."""
    variant = filters.get("variant")
    if not variant:
        return
    if variant not in VARIANTS:
        frappe.throw(_(NO_VARIANT).format(variant))
    if variant == VARIANT_MONTHS:
        filters.period_step = STEP_MONTH
    elif variant == VARIANT_DAYS:
        filters.period_step = STEP_DAY
    else:
        filters.by_corr = 1


def get_header(filters):
    return [
        _(HEADER).format(filters.account, formatdate(filters.date_from, "dd.mm.yyyy"), formatdate(filters.date_to, "dd.mm.yyyy")),
        "{0}: {1}".format(_("Organizations"), ", ".join(organization_titles(filters.organizations))),
    ]


def periods(date_from, date_to, step):
    """[(label, first day, last day)] of the steps in the interval; the first and the last are cut by the interval."""
    date_from, date_to = getdate(date_from), getdate(date_to)
    result, day = [], date_from
    while day <= date_to:
        if step == STEP_DAY:
            last, label = day, formatdate(day, "dd.mm.yyyy")
        elif step == STEP_WEEK:
            last = add_days(day, 6 - day.weekday())
            label = None
        elif step == STEP_MONTH:
            last, label = get_last_day(day), f"{MONTHS[day.month - 1]} {day.year}"
        elif step == STEP_QUARTER:
            quarter = (day.month - 1) // 3
            last = get_last_day(add_months(getdate(f"{day.year}-{quarter * 3 + 1:02d}-01"), 2))
            label = f"{QUARTERS[quarter]} кв. {day.year}"
        else:
            last, label = getdate(f"{day.year}-12-31"), f"{day.year} рік"
        last = min(last, date_to)
        if label is None:
            label = f"{formatdate(day, 'dd.mm.yyyy')} – {formatdate(last, 'dd.mm.yyyy')}"
        result.append((label, day, last))
        day = add_days(last, 1)
    return result


def _groups(filters):
    """The groups of the account (one per postable subaccount) and whether one of them is read from the entries only."""
    pairs = osv._groups(filters.account, [], osv._subconto_filters(filters.subconto_filters))
    return [group for group, _slow in pairs], any(slow for _group, slow in pairs)


def _net(groups, at, filters):
    """The collapsed balance (Dr minus Cr) of the account at the end of the day ``at``."""
    result = aq.acc_balance(
        REGISTER, at, groups, organizations=filters.organizations, currency=filters.currency or None
    )
    return flt(sum(item["amount"] for item in result.values()), 2)


def _turnover(groups, first, last, filters):
    result = aq.acc_turnover(
        REGISTER, first, add_days(last, 1), groups, organizations=filters.organizations, currency=filters.currency or None
    )
    return flt(sum(vec[0] for vec in result.values()), 2), flt(sum(vec[1] for vec in result.values()), 2)


def _corr_turnover(groups, first, last, filters):
    """{corr account: [Dr of the account, Cr of the account]} of the days."""
    totals = {}
    result = aq.acc_corr_turnover(
        REGISTER, first, add_days(last, 1), groups, organizations=filters.organizations, currency=filters.currency or None
    )
    for (_own, corr), vec in result.items():
        total = totals.setdefault(corr, [0.0, 0.0])
        total[0] += vec[0]
        total[1] += vec[1]
    return totals


def _split(net):
    net = flt(net, 2)
    return (net, 0.0) if net > 0 else (0.0, -net)


def get_columns(filters=None):
    filters = frappe._dict(filters or {})
    columns = [{"fieldname": "period", "label": _("Period"), "fieldtype": "Data", "width": 180}]
    for key, label in (("opening", "Opening Balance"), ("turnover", "Turnover"), ("closing", "Closing Balance")):
        for side, side_label in (("dr", "Dr"), ("cr", "Cr")):
            columns.append(
                {
                    "fieldname": f"{key}_{side}",
                    "label": _("{0} {1}").format(_(label), _(side_label)),
                    "fieldtype": "Currency",
                    "precision": 2,
                    "width": 140,
                }
            )
    for corr in filters.get("corr_accounts") or []:
        for side, side_label in (("dr", "Debit"), ("cr", "Credit")):
            columns.append(
                {
                    "fieldname": f"corr:{corr}:{side}",
                    "label": f"{_(side_label)} {corr}",
                    "fieldtype": "Currency",
                    "precision": 2,
                    "width": 120,
                }
            )
    return columns


def get_data(filters=None):
    data, _corr = calculate(prepare_filters(filters))
    return data


def calculate(filters):
    """Rows by the periods and the total row; the second value is the sorted list of the correspondent accounts."""
    groups, slow = _groups(filters)
    by_corr = bool(int(filters.get("by_corr") or 0))
    date_from, date_to = getdate(filters.date_from), getdate(filters.date_to)
    red = osv._red_side(filters.account)
    # the balance is not readable from the totals of a «turnover only» subconto
    balance = not slow
    opening_all = _net(groups, add_days(date_from, -1), filters) if balance else 0.0
    rows, corr_all = [], set()
    running, turnover_dr, turnover_cr = opening_all, 0.0, 0.0
    corr_sums = {}
    for label, first, last in periods(date_from, date_to, filters.period_step):
        t_dr, t_cr = _turnover(groups, first, last, filters)
        corr = _corr_turnover(groups, first, last, filters) if by_corr else {}
        opening = running
        closing = flt(opening + t_dr - t_cr, 2)
        running = closing
        turnover_dr += t_dr
        turnover_cr += t_cr
        if not t_dr and not t_cr and not opening and not closing:
            continue
        row = {"period": label, "turnover_dr": t_dr, "turnover_cr": t_cr, "red_side": red,
               "period_from": str(first), "period_to": str(last)}
        documents = _documents(groups, first, last, filters, opening, balance, by_corr) if filters.get("_by_registrar") else []
        if documents:
            row.update(indent=0, bold=1, is_group=1)
        for part, net in (("opening", opening), ("closing", closing)):
            dr, cr = _split(net) if balance else (None, None)
            row[f"{part}_dr"], row[f"{part}_cr"] = dr, cr
        for account, (dr, cr) in corr.items():
            corr_all.add(account)
            row[f"corr:{account}:dr"], row[f"corr:{account}:cr"] = flt(dr, 2), flt(cr, 2)
            total = corr_sums.setdefault(account, [0.0, 0.0])
            total[0] += dr
            total[1] += cr
        rows.append(row)
        for document in documents:
            document.update(red_side=red, period_from=str(first), period_to=str(last))
            corr_all.update(key.split(":")[1] for key in document if key.startswith("corr:"))
            rows.append(document)
    total_row = {"period": _("Total"), "bold": 1, "turnover_dr": flt(turnover_dr, 2), "turnover_cr": flt(turnover_cr, 2), "red_side": red}
    for part, net in (("opening", opening_all), ("closing", running)):
        dr, cr = _split(net) if balance else (None, None)
        total_row[f"{part}_dr"], total_row[f"{part}_cr"] = dr, cr
    for account, (dr, cr) in corr_sums.items():
        total_row[f"corr:{account}:dr"], total_row[f"corr:{account}:cr"] = flt(dr, 2), flt(cr, 2)
    rows.append(total_row)
    return rows, sorted(corr_all)


def _documents(groups, first, last, filters, opening, balance, by_corr):
    """The rows of the documents of a period (the level «Документ-реєстратор», administration/report/registrar_level):
    in their order, with their turnover (and the turnover with every correspondent account) and the balance running
    from the opening of the period; a double click opens the document (`bo_document`)."""
    from beeone_app.administration.report import registrar_level

    result, moments = structure.registrar_turnover(
        groups, first, add_days(last, 1), filters.organizations, filters.currency or None, corr=by_corr
    )
    sums = {}  # registrar -> [dr, cr, {corr: [dr, cr]}]
    for key, vec in result.items():
        reg = key[3]
        item = sums.setdefault(reg, [0.0, 0.0, {}])
        item[0] += vec[0]
        item[1] += vec[1]
        if by_corr:
            pair = item[2].setdefault(key[4], [0.0, 0.0])
            pair[0] += vec[0]
            pair[1] += vec[1]
    titles = structure.registrar_titles(sums)
    order = structure.registrar_order(moments)
    rows, running = [], opening
    for reg in sorted(sums, key=order):
        dr, cr, corr = sums[reg]
        if not flt(dr, 2) and not flt(cr, 2):
            continue
        row = {"period": titles.get(reg, reg), "indent": 1, "group_dimension": structure.REGISTRAR, "registrar": reg,
               "bo_document": registrar_level.document(reg, titles.get(reg)),
               "turnover_dr": flt(dr, 2), "turnover_cr": flt(cr, 2)}
        for part, net in (("opening", running), ("closing", running + dr - cr)):
            row[f"{part}_dr"], row[f"{part}_cr"] = _split(net) if balance else (None, None)
        running += dr - cr
        for account, (c_dr, c_cr) in corr.items():
            row[f"corr:{account}:dr"], row[f"corr:{account}:cr"] = flt(c_dr, 2), flt(c_cr, 2)
        rows.append(row)
    return rows


def get_report_structure(filters=None):
    """The tab «Структура»: the rows are the periods of the step of the parameters; «Документ-реєстратор» puts the
    documents of the turnover under every period. The resources are the balances and the turnover, Dr over Cr, and the
    turnover with every correspondent account."""
    filters = frappe._dict(filters or {})
    resources = structure.side_resources(
        (("opening", "Opening Balance"), ("turnover", "Turnover"), ("closing", "Closing Balance"))
    )
    resources += [
        (f"corr:{corr}", corr, ((f"corr:{corr}:dr", "Debit"), (f"corr:{corr}:cr", "Credit")))
        for corr in filters.get("corr_accounts") or []
    ]
    return structure.declare(
        [("period", "Period"), structure.registrar_dimension()], ["period"], resources=resources
    )


def execute(filters=None):
    check_access()
    filters = prepare_filters(filters)
    apply_variant(filters)
    validate_filters(filters)
    settings = structure.settings_of(REPORT)
    filters._by_registrar = structure.REGISTRAR in (structure.chosen_levels(get_report_structure(filters), settings) or [])
    data, corr_accounts = calculate(filters)
    filters.corr_accounts = corr_accounts
    columns, data = structure.stack(get_columns(filters), data, get_report_structure(filters), settings, bold=False)
    return columns, data, get_header(filters)


def _drill_filters(filters):
    filters = prepare_filters(json.loads(filters) if isinstance(filters, str) else filters)
    return filters


@frappe.whitelist()
def drill_card(filters, period_from=None, period_to=None):
    """Filters of «Ledger Account Card» for a period row: the account, the bounds of the period and the selections."""
    check_access()
    filters = _drill_filters(filters)
    return {
        "date_from": str(getdate(period_from or filters.date_from)),
        "date_to": str(getdate(period_to or filters.date_to)),
        "organization": filters.organizations[0],
        "account": filters.account,
        "subconto_filters": json.dumps(osv._subconto_filters(filters.subconto_filters), ensure_ascii=False),
        "currency": filters.get("currency") or None,
    }


@frappe.whitelist()
def drill_corr(filters, corr_account, side="dr", period_from=None, period_to=None):
    """Filters of «Ledger Journal» for a correspondence cell: ``side`` is the side of the account (dr: Dr account / Cr corr.)."""
    check_access()
    filters = _drill_filters(filters)
    own, other = (filters.account, corr_account) if side == "dr" else (corr_account, filters.account)
    return {
        "date_from": str(getdate(period_from or filters.date_from)),
        "date_to": str(getdate(period_to or filters.date_to)),
        "organizations": list(filters.organizations),
        "account_dr": own,
        "account_cr": other,
    }


@frappe.whitelist()
def check_correctness(filters):
    """Closing of every row = opening of the next; the totals against the account turnovers of the trial balance."""
    from beeone_app.ledger.report.ledger_trial_balance import ledger_trial_balance as trial

    check_access()
    filters = _drill_filters(filters)
    apply_variant(filters)
    validate_filters(filters)
    data, _corr = calculate(filters)
    rows, total = data[:-1], data[-1]
    broken = [
        later["period"]
        for earlier, later in zip(rows, rows[1:])
        if earlier["closing_dr"] is not None
        and abs((flt(earlier["closing_dr"]) - flt(earlier["closing_cr"])) - (flt(later["opening_dr"]) - flt(later["opening_cr"]))) > 0.005
    ]
    osv_rows = trial.data(
        frappe._dict(
            date_from=filters.date_from, date_to=filters.date_to, organizations=list(filters.organizations),
            detail_level="Рахунки", expanded_balance=0, off_balance=0, by_currency=0, with_quantity=0,
            accounts=[filters.account], hide_empty=0, department=None,
        )
    )
    osv_row = next((row for row in osv_rows if not row.get("indent") and not row.get("bold")), {})
    return {
        "broken_chain": broken,
        "turnover_dr": total["turnover_dr"],
        "turnover_cr": total["turnover_cr"],
        "osv_turnover_dr": flt(osv_row.get("turnover_dr"), 2),
        "osv_turnover_cr": flt(osv_row.get("turnover_cr"), 2),
    }
