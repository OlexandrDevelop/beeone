# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""BUH-252: registry of tax difference kinds (docs/бухоблік/звіт-податкові-різниці.md › Види різниць).

A kind has the PKU article and three functions over (organization, date_from, date_to): `book_amount`, `tax_amount`
and `adjustment(book, tax)` (+ increases, − decreases the financial result). `components` lists the rows under the
kind (asset, provision, counterparty). The amounts are calculated by the following tasks of the report; until then
every kind returns zero amounts and no components.
"""

import frappe
from frappe.utils import add_days, add_months, flt, get_first_day, getdate

from beeone_app.assets import enums, norms


def _zero(organization, date_from, date_to):
    return 0.0


def _no_components(organization, date_from, date_to):
    return []


def _book_minus_tax(book, tax):
    return flt(book - tax, 2)


def _minus_tax(book, tax):
    return flt(-tax, 2)


# ---------------------------------------------------------------- amortization (BUH-253, ПКУ ст. 138)

# minimum useful life in months of an intangible by the group of ПКУ ст. 138.3.4: groups 1–3 follow the term of the
# right (no minimum), the group 4 (industrial property) — 5 years, groups 5, 6 — 2 years
INTANGIBLE_MIN_LIFE = {key: value or 0 for key, value in enums.INTANGIBLE_TAX_GROUP_MIN_MONTHS.items()}
# the minimum life of the fixed assets: the register «Asset Group Norm» by the ПКУ group of the asset
# (beeone_app.assets.norms; the initial values — enums.TAX_FIXED_GROUPS, ст. 138.3.3)
NORM_DOCTYPE = norms.NORM_DOCTYPE


def _tax_group_of(asset_group, tax_group):
    return tax_group or enums.default_tax_group(asset_group)


def _params_on(organization, asset, month):
    """The latest depreciation parameters of the register valid in the month, else the catalog defaults."""
    from beeone_app.assets.doctype.depreciation.depreciation import parameters

    values = dict(parameters(organization, asset, month))
    values["non_production"] = (
        frappe.db.get_value(
            "Asset Depreciation Params",
            {"organization": organization, "asset": asset, "valid_from": ("<=", month)},
            "non_production",
            order_by="valid_from desc",
        )
        or 0
    )
    return values


def _expense_month(organization, asset, period_month):
    """The month the expense of an accrual row falls in: «100 % при введенні» is expensed by the acceptance (ПОМ-4) in the
    month of the commissioning — the month before its accrual row (ПКУ ст. 138.3.3; T-3022), else the month of the row."""
    from beeone_app.assets.doctype.depreciation.depreciation import is_once_100

    month = getdate(period_month)
    return add_months(month, -1) if is_once_100(organization, asset, month) else month


def _book_rows(organization, date_from, date_to):
    """Rows of the posted «Нарахування амортизації» of the period (НА-1: Дт витрат, Кт 131 / 132 / 133); the rows of
    «100 % при введенні» are taken by the month of the expense, one month before the accrual (T-3022)."""
    first, last = get_first_day(getdate(date_from)), getdate(date_to)
    rows = _book_rows_raw(organization, first, add_months(last, 1))
    return [r for r in rows if first <= _expense_month(organization, r.asset, r.period_month) <= last]


def _book_rows_raw(organization, date_from, date_to):
    return frappe.db.sql(
        """select d.period_month, r.asset, r.cost, r.amount
        from "tabDepreciation Row" r join "tabDepreciation" d on d.name = r.parent
        where d.docstatus = 1 and d.deletion_mark = 0 and d.organization = %s
          and d.period_month >= %s and d.period_month <= %s""",
        (organization, get_first_day(getdate(date_from)), getdate(date_to)),
        as_dict=True,
    )


def _disposals(organization, date_from, date_to):
    """Items of the assets disposed in the period (СМ-2, СМ-3): cost, wear before, final depreciation, residual value."""
    return frappe.db.sql(
        """select i.asset, d.posting_date, sum(i.cost) as cost, sum(i.depreciation_before) as depreciation_before,
          sum(i.final_depreciation) as final_depreciation, sum(i.residual_value) as residual
        from "tabAsset Disposal Item" i join "tabAsset Disposal" d on d.name = i.parent
        where d.docstatus = 1 and d.deletion_mark = 0 and d.organization = %s
          and d.posting_date >= %s and d.posting_date <= %s
        group by i.asset, d.posting_date""",
        (organization, getdate(date_from), getdate(date_to)),
        as_dict=True,
    )


def _revaluation_cost(organization, asset, up_to):
    """Σ of the change of the cost by the revaluation / write-down of the asset up to the date (inclusive): the tax cost
    does not include it (ст. 138.1, 138.2), so it is taken out of the cost of the book depreciation (the cost of a row
    is the balance at the beginning of its month, so the revaluations before the month are taken)."""
    value = frappe.db.sql(
        """select sum(new_cost - old_cost) from "tabAsset Revaluation"
        where docstatus = 1 and deletion_mark = 0 and organization = %s and asset = %s and posting_date <= %s""",
        (organization, asset, getdate(up_to)),
    )[0][0]
    return flt(value, 2)


def _revaluation_results(organization, date_from, date_to):
    """{asset: (expense 975, income 746)} of the revaluation (МП-4) in the period: the result of a revaluation is not a
    tax expense or income, so it is a difference."""
    rows = frappe.db.sql(
        """select r.asset,
          sum(case when e.account_dr like '975%%' then e.amount else 0 end) as expense,
          sum(case when e.account_cr like '746%%' then e.amount else 0 end) as income
        from "tabLedger Entry" e join "tabAsset Revaluation" r on r.name = e.registrar
        where e.registrar_type = 'Asset Revaluation' and e.rule_code = 'МП-4' and e.organization = %s
          and e.posting_date >= %s and e.posting_date <= %s group by r.asset""",
        (organization, getdate(date_from), getdate(date_to)),
        as_dict=True,
    )
    return {row.asset: (flt(row.expense, 2), flt(row.income, 2)) for row in rows}


def _impairment_results(organization, date_from, date_to):
    """{asset: (loss 972, recovery 742)} of the write-down (ЗК-1, ЗК-3) in the period. The recovery is taken within the
    loss charged to expenses earlier (ПКУ ст. 138.2): the loss of all the time up to the end of the period less the
    recovery of the earlier periods. The asset is the first subconto of the account 13x / 10x of the entry."""
    first, last = getdate(date_from), getdate(date_to)
    rows = frappe.db.sql(
        """select case when account_dr like '972%%' then subconto_cr_1 else subconto_dr_1 end as asset,
          sum(case when account_dr like '972%%' and posting_date >= %s then amount else 0 end) as loss,
          sum(case when account_cr like '742%%' and posting_date >= %s then amount else 0 end) as recovery,
          sum(case when account_dr like '972%%' then amount else 0 end) as loss_total,
          sum(case when account_cr like '742%%' and posting_date < %s then amount else 0 end) as recovery_before
        from "tabLedger Entry"
        where organization = %s and rule_code in ('ЗК-1', 'ЗК-3') and posting_date <= %s
        group by 1""",
        (first, first, first, organization, last),
        as_dict=True,
    )
    result = {}
    for row in rows:
        allowed = max(min(flt(row.recovery, 2), flt(row.loss_total, 2) - flt(row.recovery_before, 2)), 0)
        if row.asset and (flt(row.loss, 2) or allowed):
            result[row.asset] = (flt(row.loss, 2), flt(allowed, 2))
    return result


def _opening_depreciation(organization, asset):
    """The wear accepted with the asset: the tax accumulated amortization starts from the same amount."""
    value = frappe.db.sql(
        """select sum(i.opening_depreciation) from "tabAsset Acquisition Item" i
        join "tabAsset Acquisition" d on d.name = i.parent
        where d.docstatus = 1 and d.deletion_mark = 0 and d.organization = %s and i.asset = %s""",
        (organization, asset),
    )[0][0]
    return flt(value, 2)


def _tax_amortization_detail(organization, asset, date_from, date_to):
    """Tax depreciation of the asset: the same method, the term not below the minimum of the group, the straight line
    instead of the production method, 0 for a non-production asset; the cost without the revaluation. The months before
    the period only feed the accumulated amount. Returns the amount for the period, the accumulated amount up to the end
    of the period and the ratio of the tax to the book amount of the last month."""
    from beeone_app.assets.doctype.depreciation.depreciation import calculate_amount, money, months_between, term_start

    months = frappe.db.sql(
        """select d.period_month, r.cost, r.amount
        from "tabDepreciation Row" r join "tabDepreciation" d on d.name = r.parent
        where d.docstatus = 1 and d.deletion_mark = 0 and d.organization = %s and r.asset = %s
          and d.period_month <= %s order by d.period_month""",
        (organization, asset, add_months(getdate(date_to), 1)),
        as_dict=True,
    )
    result = {"period": 0.0, "accumulated": money(0), "ratio": 1.0}
    if not months:
        return result
    asset_group, intangible_group, tax_group = frappe.db.get_value(
        "Fixed Asset", asset, ["asset_group", "intangible_tax_group", "tax_group"]
    )
    tax_group = _tax_group_of(asset_group, tax_group)
    first = getdate(months[0].period_month)
    accumulated, year_start, year, total = money(0), money(0), first.year, money(0)
    term_from, start_residual = first, None
    for row in months:
        month = getdate(row.period_month)
        expense_month = _expense_month(organization, asset, month)
        if expense_month > getdate(date_to):
            continue
        if month.year != year:
            year, year_start = month.year, accumulated
        values = _params_on(organization, asset, month)
        if values.get("non_production"):
            continue
        cost = money(row.cost) - money(_revaluation_cost(organization, asset, add_days(month, -1)))
        if asset_group == "intangible":
            minimum = INTANGIBLE_MIN_LIFE.get(intangible_group, 0)
        else:
            minimum = norms.min_life(tax_group, month, cost)
        method = values.get("depreciation_method")
        if method == "production":
            method = "straight_line"
        life = max(int(values.get("useful_life_months") or 0), minimum)
        restarted = term_start(organization, asset, month)
        if restarted and restarted > first:
            if restarted != term_from:
                # the term was restarted (a write-down, a modernization with a new term): the parameters carry the REST of
                # the term, so the tax months are counted from the restart and the tax residual at that moment is spread
                # over it; the minimum term of the group is reduced by the months already elapsed (ПКУ ст. 138.3.3)
                term_from, start_residual = restarted, cost - accumulated
            life = max(
                int(values.get("useful_life_months") or 0), max(minimum - months_between(first, term_from), 0)
            )
        amount = calculate_amount(
            method,
            cost,
            accumulated,
            liquidation_value=values.get("liquidation_value"),
            life_months=life,
            elapsed_months=months_between(term_from, month),
            year_start_accumulated=year_start,
            start_residual=start_residual,
        )
        accumulated += amount
        if flt(row.amount) > 0:
            result["ratio"] = min(float(amount) / flt(row.amount), 1.0)
        if expense_month >= get_first_day(getdate(date_from)):
            total += amount
    result.update(period=flt(total, 2), accumulated=accumulated)
    return result


def _tax_amortization(organization, asset, date_from, date_to):
    return _tax_amortization_detail(organization, asset, date_from, date_to)["period"]


def _tax_residual(organization, asset, item, date_to):
    """Tax residual value of a disposed asset (ст. 138.2): the cost without the revaluation less the tax wear (the
    opening wear, the tax amortization and the final depreciation of the disposal at the ratio of the last month). A
    non-production asset has none (its cost was not a tax expense)."""
    from beeone_app.assets.doctype.depreciation.depreciation import money

    if _params_on(organization, asset, get_first_day(getdate(item.posting_date))).get("non_production"):
        return 0.0, 0.0
    detail = _tax_amortization_detail(organization, asset, getdate(date_to), getdate(date_to))
    final = flt(item.final_depreciation, 2) * detail["ratio"]
    cost = flt(item.cost, 2) - _revaluation_cost(organization, asset, item.posting_date)
    wear = flt(_opening_depreciation(organization, asset) + flt(detail["accumulated"]) + final, 2)
    return flt(max(cost - wear, 0), 2), flt(final, 2)


_CACHE = {}


def _amortization_by_asset(organization, date_from, date_to):
    key = (organization, str(date_from), str(date_to))
    if key not in _CACHE:
        _CACHE[key] = _calculate_amortization(organization, date_from, date_to)
    return _CACHE[key]


def _calculate_amortization(organization, date_from, date_to):
    """Per asset: the book amount — the depreciation, the final depreciation and the residual value of the disposal, the
    expense (975) less the income (746) of the revaluation; the tax amount — the tax amortization, the tax final
    depreciation and the tax residual value of the disposal."""
    book, tax = {}, {}
    for row in _book_rows(organization, date_from, date_to):
        book[row.asset] = book.get(row.asset, 0) + flt(row.amount, 2)
    for item in _disposals(organization, date_from, date_to):
        book[item.asset] = book.get(item.asset, 0) + flt(item.residual, 2) + flt(item.final_depreciation, 2)
        residual, final = _tax_residual(organization, item.asset, item, date_to)
        tax[item.asset] = tax.get(item.asset, 0) + residual + final
    for asset, (expense, income) in _revaluation_results(organization, date_from, date_to).items():
        book[asset] = book.get(asset, 0) + expense - income
    # the write-down 972 is added back to the result (ст. 138.1), the recovery 742 within it is deducted (ст. 138.2)
    for asset, (loss, recovery) in _impairment_results(organization, date_from, date_to).items():
        book[asset] = book.get(asset, 0) + loss
        tax[asset] = tax.get(asset, 0) + recovery
    result = {}
    for asset in sorted(set(book) | set(tax)):
        amount = _tax_amortization(organization, asset, date_from, date_to) if asset in book else 0.0
        result[asset] = {"book_amount": flt(book.get(asset, 0), 2), "tax_amount": flt(amount + tax.get(asset, 0), 2)}
    return result


def amortization_book(organization, date_from, date_to):
    return flt(sum(v["book_amount"] for v in _amortization_by_asset(organization, date_from, date_to).values()), 2)


def amortization_tax(organization, date_from, date_to):
    return flt(sum(v["tax_amount"] for v in _amortization_by_asset(organization, date_from, date_to).values()), 2)


def amortization_components(organization, date_from, date_to):
    """A component per asset: book and tax amortization (the breakdown of the row «Амортизація»)."""
    result = []
    for asset, values in sorted(_amortization_by_asset(organization, date_from, date_to).items()):
        title = frappe.db.get_value("Fixed Asset", asset, "title") or asset
        result.append({"component": title, **values})
    return result


# ---------------------------------------------------------------- reserves (BUH-254, ПКУ ст. 139.1)

# the reserve of doubtful debts (38) is not a reserve of ст. 139.1: since 2015 it is a difference of ст. 139.2 (below)
RESERVE_ACCOUNTS = ("471", "473", "474")
# credit turnover with expenses: РЕЗ-3, РЕЗ-7 (471), РЕЗ-4 (473)
RESERVE_ACCRUAL_RULES = ("РЕЗ-3", "РЕЗ-4", "РЕЗ-7")
WRITE_OFF_RULE = "КБ-1"
RESERVE_WRITE_OFF_RULE = "КБ-2"  # Дт 38 Кт 36: the receivable written off at the expense of the reserve
DOUBTFUL_ACCRUAL_RULE, DOUBTFUL_RELEASE_RULE = "РЕЗ-1", "РЕЗ-2"  # Дт 944 Кт 38 / Дт 38 Кт 719
DOUBTFUL_RESERVE = "38"
DEBT_ADJUSTMENT = "Debt Adjustment"
PROFIT_RETURN = "profit_return"
DECLARATION_INCREASE_ROW, DECLARATION_DECREASE_ROW, DECLARATION_OBJECT_ROW = "10", "11", "12"


def _account_condition(column):
    return "(" + " or ".join(f"{column} like %s" for _account in RESERVE_ACCOUNTS) + ")", [
        f"{account}%" for account in RESERVE_ACCOUNTS
    ]


def _reserve_turnover(organization, date_from, date_to, side):
    """{account: amount} of the reserve accounts for the period: credit with the accrual rules, debit as a whole."""
    condition, values = _account_condition(f"account_{side}")
    sql = f"""select account_{side} as account, sum(amount) as amount from "tabLedger Entry"
        where organization = %s and posting_date >= %s and posting_date <= %s and {condition}"""
    params = [organization, getdate(date_from), getdate(date_to)] + values
    if side == "cr":
        sql += " and rule_code in (" + ", ".join(["%s"] * len(RESERVE_ACCRUAL_RULES)) + ")"
        params += list(RESERVE_ACCRUAL_RULES)
    sql += f" group by account_{side} order by account_{side}"
    return {row.account: flt(row.amount, 2) for row in frappe.db.sql(sql, params, as_dict=True)}


def reserves_book(organization, date_from, date_to):
    """Accrued for the period (the expenses credited to the reserve accounts)."""
    return flt(sum(_reserve_turnover(organization, date_from, date_to, "cr").values()), 2)


def reserves_tax(organization, date_from, date_to):
    """Used for the period (the debit turnover of the reserve accounts)."""
    return flt(sum(_reserve_turnover(organization, date_from, date_to, "dr").values()), 2)


def reserves_components(organization, date_from, date_to):
    """Separate rows: «+ нараховано» and «− використано» per reserve account (the account card is the drill-down)."""
    result = []
    for account, amount in _reserve_turnover(organization, date_from, date_to, "cr").items():
        result.append({"component": f"Нараховано: рахунок {account}", "account": account, "book_amount": amount})
    for account, amount in _reserve_turnover(organization, date_from, date_to, "dr").items():
        result.append({"component": f"Використано: рахунок {account}", "account": account, "tax_amount": amount})
    return result


# ---------------------------------------------------------------- doubtful and hopeless debts (ПКУ ст. 139.2)


def _write_offs(organization, date_from, date_to, rule=WRITE_OFF_RULE, hopeless=False):
    """Write-off of receivables by the rule (КБ-1 without the reserve, КБ-2 at its expense); `hopeless` — only the
    adjustments marked as hopeless debt (ст. 14.1.11)."""
    join = ""
    if hopeless:
        join = (
            f' join "tabDebt Adjustment" a on a.name = e.registrar and e.registrar_type = %s'
            " and a.is_hopeless_debt = 1 and a.deletion_mark = 0"
        )
    # КБ-2 also posts the off-balance 071 (no credit account): only the write-off from the reserve counts
    reserve = f" and e.account_dr like '{DOUBTFUL_RESERVE}%%'" if rule == RESERVE_WRITE_OFF_RULE else ""
    sql = f"""select sum(e.amount) from "tabLedger Entry" e{join}
        where e.organization = %s and e.posting_date >= %s and e.posting_date <= %s and e.rule_code = %s{reserve}"""
    params = ([DEBT_ADJUSTMENT] if hopeless else []) + [organization, getdate(date_from), getdate(date_to), rule]
    return flt(frappe.db.sql(sql, params)[0][0], 2)


def _doubtful_reserve(organization, date_from, date_to, rule):
    """The accrual (РЕЗ-1, Кт 38) or the release (РЕЗ-2, Дт 38) of the reserve of doubtful debts in the dates."""
    side = "cr" if rule == DOUBTFUL_ACCRUAL_RULE else "dr"
    return flt(frappe.db.sql(
        f"""select sum(amount) from "tabLedger Entry" where organization = %s and posting_date >= %s
        and posting_date <= %s and rule_code = %s and account_{side} like %s""",
        (organization, getdate(date_from), getdate(date_to), rule, f"{DOUBTFUL_RESERVE}%"))[0][0], 2)


def doubtful_release(organization, date_from, date_to):
    """The release of the reserve (ст. 139.2.2) within the accruals that have increased the result before: the reserve
    accrued up to the end of the period less the release of the earlier periods."""
    released = _doubtful_reserve(organization, date_from, date_to, DOUBTFUL_RELEASE_RULE)
    accrued = _doubtful_reserve(organization, "1900-01-01", date_to, DOUBTFUL_ACCRUAL_RULE)
    earlier = _doubtful_reserve(organization, "1900-01-01", frappe.utils.add_days(getdate(date_from), -1),
                                DOUBTFUL_RELEASE_RULE)
    return flt(max(min(released, accrued - earlier), 0), 2)


def debts_book(organization, date_from, date_to):
    """Increases (ст. 139.2.1): the reserve of doubtful debts accrued and the write-off without the reserve."""
    return flt(
        _doubtful_reserve(organization, date_from, date_to, DOUBTFUL_ACCRUAL_RULE)
        + _write_offs(organization, date_from, date_to), 2)


def debts_tax(organization, date_from, date_to):
    """Decreases (ст. 139.2.2): the release of the reserve and the write-off of the hopeless debts (ст. 14.1.11) with or
    without the reserve; a written off debt that is not hopeless decreases nothing."""
    return flt(
        doubtful_release(organization, date_from, date_to)
        + _write_offs(organization, date_from, date_to, hopeless=True)
        + _write_offs(organization, date_from, date_to, RESERVE_WRITE_OFF_RULE, hopeless=True), 2)


def debts_components(organization, date_from, date_to):
    return [
        {
            "component": "Нараховано резерв сумнівних боргів",
            "account": DOUBTFUL_RESERVE,
            "book_amount": _doubtful_reserve(organization, date_from, date_to, DOUBTFUL_ACCRUAL_RULE),
        },
        {
            "component": "Списання боргу без резерву",
            "account": "944",
            "book_amount": _write_offs(organization, date_from, date_to),
        },
        {
            "component": "Зменшено резерв сумнівних боргів",
            "account": DOUBTFUL_RESERVE,
            "tax_amount": doubtful_release(organization, date_from, date_to),
        },
        {
            "component": "Безнадійна заборгованість без резерву (ст. 14.1.11)",
            "account": "944",
            "tax_amount": _write_offs(organization, date_from, date_to, hopeless=True),
        },
        {
            "component": "Безнадійна заборгованість за рахунок резерву (ст. 14.1.11)",
            "account": DOUBTFUL_RESERVE,
            "tax_amount": _write_offs(organization, date_from, date_to, RESERVE_WRITE_OFF_RULE, hopeless=True),
        },
    ]


# ---------------------------------------------------------------- losses of the past years (ПКУ ст. 140.4.4)


def _declarations(organization, **filters):
    return frappe.get_all(
        "Regulated Report",
        filters={
            "organization": organization,
            "report_kind": PROFIT_RETURN,
            "status": ("not in", ("outdated", "rejected")),
            **filters,
        },
        fields=["name"],
        order_by="creation desc",
        limit_page_length=1,
    )


def _declaration_row(report, row_code, manual_only=False):
    filters = {"parent": report, "parenttype": "Regulated Report", "row_code": row_code}
    if manual_only:
        filters["is_manual"] = 1
    rows = frappe.get_all("Regulated Report Row", filters=filters, fields=["value"], limit_page_length=1)
    return flt(rows[0].value, 2) if rows else 0.0


def prior_loss_amount(organization, date_from, date_to):
    """Negative taxable object of the previous year (the year declaration) in full: the general rule of ст. 140.4.4
    has no limit. The 50 % limit of a large taxpayer (ВПП) — with its 10 % exception — is not derived from the income
    (docs/звітність/декларація-прибуток.md, T-2513): its allowed part is entered as `loss_used` of the declaration."""
    year = getdate(date_from).year - 1
    found = _declarations(organization, periodicity="year", year=year)
    if not found:
        return 0.0
    taxable = _declaration_row(found[0].name, DECLARATION_OBJECT_ROW)
    if taxable >= 0:
        return 0.0
    return flt(-taxable, 2)


# ---------------------------------------------------------------- manual differences (declaration)


def _manual_values(organization, date_from, date_to):
    """(increase, decrease) entered by hand in the declaration of the same period."""
    found = _declarations(organization, period_from=getdate(date_from), period_to=getdate(date_to))
    if not found:
        return 0.0, 0.0
    return (
        _declaration_row(found[0].name, DECLARATION_INCREASE_ROW, manual_only=True),
        _declaration_row(found[0].name, DECLARATION_DECREASE_ROW, manual_only=True),
    )


def manual_book(organization, date_from, date_to):
    return _manual_values(organization, date_from, date_to)[0]


def manual_tax(organization, date_from, date_to):
    return _manual_values(organization, date_from, date_to)[1]


def manual_components(organization, date_from, date_to):
    increase, decrease = _manual_values(organization, date_from, date_to)
    result = []
    if increase:
        result.append({"component": "Збільшення (вручну)", "book_amount": increase})
    if decrease:
        result.append({"component": "Зменшення (вручну)", "tax_amount": decrease})
    return result


TAX_DIFFERENCE_KINDS = [
    {
        "kind": "Амортизація необоротних активів",
        "article": "ст. 138.1, 138.2",
        "book_amount": amortization_book,
        "tax_amount": amortization_tax,
        "adjustment": _book_minus_tax,
        "components": amortization_components,
    },
    {
        "kind": "Резерви і забезпечення",
        "article": "ст. 139.1",
        "book_amount": reserves_book,
        "tax_amount": reserves_tax,
        "adjustment": _book_minus_tax,
        "components": reserves_components,
    },
    {
        "kind": "Сумнівні та безнадійні борги",
        "article": "ст. 139.2",
        "book_amount": debts_book,
        "tax_amount": debts_tax,
        "adjustment": _book_minus_tax,
        "components": debts_components,
    },
    {
        "kind": "Збитки минулих років",
        "article": "ст. 140.4.4",
        "book_amount": _zero,
        "tax_amount": prior_loss_amount,
        "adjustment": _minus_tax,
        "components": _no_components,
    },
    {
        "kind": "Трансфертне ціноутворення, платежі нерезидентам, у юрисдикції з низьким рівнем оподаткування",
        "article": "ст. 39, 140.5.4, 140.5.7",
        "book_amount": manual_book,
        "tax_amount": manual_tax,
        "adjustment": _book_minus_tax,
        "components": manual_components,
    },
]

AMORTIZATION_KIND = TAX_DIFFERENCE_KINDS[0]["kind"]
LOSS_KIND, MANUAL_KIND = TAX_DIFFERENCE_KINDS[3]["kind"], TAX_DIFFERENCE_KINDS[4]["kind"]


def declaration_differences(organization, date_from, date_to):
    """(increase, decrease) of the declaration lines 10 / 11 (the totals 01 / 02 of the appendix РІ) from the kinds of
    the report, gross as РІ has them: the book amount of a kind increases, its tax amount decreases. The manual kind (it reads lines 10 / 11 of the declaration itself) and the
    losses of the past years (the documented `loss_used` of the declaration, T-2513) are left out."""
    increase = decrease = 0.0
    for row in kind_rows(organization, date_from, date_to):
        if row["indent"] or row["kind"] in (LOSS_KIND, MANUAL_KIND):
            continue
        increase += row["book_amount"]
        decrease += row["tax_amount"]
    return flt(increase, 2), flt(decrease, 2)


def kind_rows(organization, date_from, date_to, only_kind=None):
    """Report rows: a row per kind (`indent` 0) followed by its components (`indent` 1)."""
    _CACHE.clear()  # the amounts of one report run are calculated once
    rows = []
    for entry in TAX_DIFFERENCE_KINDS:
        if only_kind and entry["kind"] != only_kind:
            continue
        book = flt(entry["book_amount"](organization, date_from, date_to), 2)
        tax = flt(entry["tax_amount"](organization, date_from, date_to), 2)
        rows.append(
            {
                "kind": entry["kind"],
                "article": entry["article"],
                "book_amount": book,
                "tax_amount": tax,
                "adjustment": entry["adjustment"](book, tax),
                "indent": 0,
            }
        )
        for part in entry["components"](organization, date_from, date_to):
            rows.append(
                {
                    "kind": part["component"],
                    "article": entry["article"],
                    "book_amount": flt(part.get("book_amount"), 2),
                    "tax_amount": flt(part.get("tax_amount"), 2),
                    "adjustment": entry["adjustment"](flt(part.get("book_amount"), 2), flt(part.get("tax_amount"), 2)),
                    "account": part.get("account"),
                    "indent": 1,
                }
            )
    return rows
