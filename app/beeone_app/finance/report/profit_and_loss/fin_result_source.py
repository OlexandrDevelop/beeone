"""Profit And Loss, source «Фінансовий результат» (FIN-364): closed-months register totals by group without articles."""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from beeone_app.finance.choice import month_starts, report_organizations
from beeone_app.finance.enums import label
from beeone_app.finance.report.profit_and_loss.closed_months import is_closed
from beeone_app.finance.report.profit_and_loss.columns import percent

AMOUNT_PRECISION = 2

GROUPS_TO_GROSS = ("income", "cost_of_goods")
GROUPS_AFTER_GROSS = ("direct_expense", "allocated_expense", "other", "exchange_difference")
ALL_GROUPS = GROUPS_TO_GROSS + GROUPS_AFTER_GROSS


def fetch_fin_result_totals(filters):
    """Register totals from `tabFinancial Result` per (organization, month, business_line, item_group) for closed months only.

    Open months in the range are excluded (their data is empty with a warning, FIN-360).
    """
    conditions = ["fr.posting_date between %(period_from)s and %(period_to)s"]
    values = {
        "period_from": str(filters.get("period_from")),
        "period_to": str(filters.get("period_to")),
    }
    if filters.get("organization"):
        conditions.append("fr.organization = %(organization)s")
        values["organization"] = filters.get("organization")
    else:
        orgs = report_organizations()
        if orgs:
            conditions.append("fr.organization in %(organizations)s")
            values["organizations"] = tuple(orgs)
        else:
            return []

    if filters.get("business_line"):
        conditions.append("fr.business_line = %(business_line)s")
        values["business_line"] = filters.get("business_line")

    rows = frappe.db.sql(
        f"""
        select fr.organization, fr.posting_date,
            fr.business_line, bl.title as business_line_title,
            fr.item_group,
            sum(fr.income) as income, sum(fr.expense) as expense, sum(fr.result) as result
        from `tabFinancial Result` fr
        left join `tabBusiness Line` bl on bl.name = fr.business_line
        where {" and ".join(conditions)}
        group by fr.organization, fr.posting_date, fr.business_line, bl.title, fr.item_group
        order by bl.title, fr.item_group
        """,
        values,
        as_dict=True,
    )
    closed = {}
    valid_rows = []
    for row in rows:
        month = getdate(row.posting_date).replace(day=1)
        key = (row.organization, str(month))
        if key not in closed:
            closed[key] = is_closed(row.organization, month)
        if closed[key]:
            valid_rows.append(row)
    return valid_rows


def calculate(filters):
    """Lines structure by business line from `Financial Result` register for closed months (FIN-364).

    Ordered by business line title.
    Returns: {
        business_line: {
            "title": line_title,
            "groups": {
                group: {"income": ..., "expense": ..., "result": ..., "amount": ...}
            },
            "gross_profit": gross_profit,
            "net_result": net_result,
            "items": [
                {"group": group, "sign": sign, "amount": amount, "item": None, "item_title": None}
            ]
        }
    }
    """
    rows = fetch_fin_result_totals(filters)
    lines = {}
    for r in rows:
        bl = r.business_line
        title = r.business_line_title or r.business_line
        line = lines.setdefault(
            bl,
            {
                "title": title,
                "groups": {},
                "gross_profit": 0.0,
                "net_result": 0.0,
                "items": [],
            },
        )
        grp = r.item_group
        grp_data = line["groups"].setdefault(
            grp,
            {
                "income": 0.0,
                "expense": 0.0,
                "result": 0.0,
                "amount": 0.0,
            },
        )
        grp_data["income"] = flt(grp_data["income"] + flt(r.income), AMOUNT_PRECISION)
        grp_data["expense"] = flt(grp_data["expense"] + flt(r.expense), AMOUNT_PRECISION)
        grp_data["result"] = flt(grp_data["result"] + flt(r.result), AMOUNT_PRECISION)

    for bl, line in lines.items():
        income_grp = line["groups"].get("income", {})
        cost_grp = line["groups"].get("cost_of_goods", {})
        line["gross_profit"] = flt(
            income_grp.get("income", 0.0) - cost_grp.get("expense", 0.0), AMOUNT_PRECISION
        )
        line["net_result"] = flt(sum(g["result"] for g in line["groups"].values()), AMOUNT_PRECISION)

        # compute displayed amount and sign for each group
        for grp, g in line["groups"].items():
            if grp == "income":
                g["amount"] = flt(g["income"], AMOUNT_PRECISION)
                sign = 1
            elif grp in ("cost_of_goods", "direct_expense", "allocated_expense"):
                g["amount"] = flt(g["expense"], AMOUNT_PRECISION)
                sign = -1
            elif grp == "exchange_difference":
                # net exchange difference
                g["amount"] = flt(g["result"], AMOUNT_PRECISION)
                sign = 1
            elif grp == "other":
                if g["expense"] >= g["income"]:
                    g["amount"] = flt(g["expense"] - g["income"], AMOUNT_PRECISION)
                    sign = -1
                else:
                    g["amount"] = flt(g["income"] - g["expense"], AMOUNT_PRECISION)
                    sign = 1
            else:
                g["amount"] = flt(g["expense"] if g["expense"] else g["income"], AMOUNT_PRECISION)
                sign = 1 if g["income"] >= g["expense"] else -1
            line["items"].append(
                {
                    "group": grp,
                    "sign": sign,
                    "amount": g["amount"],
                    "item": None,
                    "item_title": None,
                }
            )

    return dict(sorted(lines.items(), key=lambda pair: pair[1]["title"]))


def build_rows(lines):
    """Rows of business lines without article breakdown, plus block «Усього» (FIN-364)."""
    if not lines:
        return []
    rows = []
    # 1. Individual business lines
    for business_line, line in lines.items():
        rows.append(
            {
                "row_label": line["title"],
                "indent": 0,
                "business_line": business_line,
                "is_line_row": 1,
                "bold": 1,
            }
        )
        income = line["groups"].get("income", {}).get("income", 0.0)

        for grp in GROUPS_TO_GROSS:
            if grp in line["groups"]:
                rows.append(
                    {
                        "row_label": _(label("result_group", grp)),
                        "indent": 1,
                        "result_group": grp,
                        "amount": line["groups"][grp]["amount"],
                        "is_group_row": 1,
                        "business_line": business_line,
                    }
                )

        gross = line["gross_profit"]
        rows.append(
            {
                "row_label": _("Валовий прибуток"),
                "indent": 1,
                "is_total": 1,
                "bold": 1,
                "amount": gross,
                "gross_profit": gross,
                "margin": percent(gross, income),
                "business_line": business_line,
            }
        )

        for grp in GROUPS_AFTER_GROSS:
            if grp in line["groups"]:
                rows.append(
                    {
                        "row_label": _(label("result_group", grp)),
                        "indent": 1,
                        "result_group": grp,
                        "amount": line["groups"][grp]["amount"],
                        "is_group_row": 1,
                        "business_line": business_line,
                    }
                )

        net = line["net_result"]
        net_row = {
            "row_label": _("Чистий фінансовий результат"),
            "indent": 1,
            "is_total": 1,
            "bold": 1,
            "amount": net,
            "net_result": net,
            "share": percent(net, income),
            "business_line": business_line,
        }
        if net < 0:
            net_row["negative"] = 1
        rows.append(net_row)

    # 2. Block «Усього» over all business lines
    merged_groups = {}
    for line in lines.values():
        for grp, g in line["groups"].items():
            mg = merged_groups.setdefault(
                grp, {"income": 0.0, "expense": 0.0, "result": 0.0, "amount": 0.0}
            )
            mg["income"] = flt(mg["income"] + g["income"], AMOUNT_PRECISION)
            mg["expense"] = flt(mg["expense"] + g["expense"], AMOUNT_PRECISION)
            mg["result"] = flt(mg["result"] + g["result"], AMOUNT_PRECISION)

    for grp, mg in merged_groups.items():
        if grp == "income":
            mg["amount"] = flt(mg["income"], AMOUNT_PRECISION)
        elif grp in ("cost_of_goods", "direct_expense", "allocated_expense"):
            mg["amount"] = flt(mg["expense"], AMOUNT_PRECISION)
        elif grp == "exchange_difference":
            mg["amount"] = flt(mg["result"], AMOUNT_PRECISION)
        elif grp == "other":
            if mg["expense"] >= mg["income"]:
                mg["amount"] = flt(mg["expense"] - mg["income"], AMOUNT_PRECISION)
            else:
                mg["amount"] = flt(mg["income"] - mg["expense"], AMOUNT_PRECISION)
        else:
            mg["amount"] = flt(mg["expense"] if mg["expense"] else mg["income"], AMOUNT_PRECISION)

    total_income = merged_groups.get("income", {}).get("income", 0.0)
    total_cost = merged_groups.get("cost_of_goods", {}).get("expense", 0.0)
    total_gross = flt(total_income - total_cost, AMOUNT_PRECISION)
    total_net = flt(sum(line["net_result"] for line in lines.values()), AMOUNT_PRECISION)

    rows.append(
        {
            "row_label": _("Усього"),
            "indent": 0,
            "is_line_row": 1,
            "bold": 1,
        }
    )

    for grp in GROUPS_TO_GROSS:
        if grp in merged_groups:
            rows.append(
                {
                    "row_label": _(label("result_group", grp)),
                    "indent": 1,
                    "result_group": grp,
                    "amount": merged_groups[grp]["amount"],
                    "is_group_row": 1,
                }
            )

    rows.append(
        {
            "row_label": _("Валовий прибуток"),
            "indent": 1,
            "is_total": 1,
            "bold": 1,
            "amount": total_gross,
            "gross_profit": total_gross,
            "margin": percent(total_gross, total_income),
        }
    )

    for grp in GROUPS_AFTER_GROSS:
        if grp in merged_groups:
            rows.append(
                {
                    "row_label": _(label("result_group", grp)),
                    "indent": 1,
                    "result_group": grp,
                    "amount": merged_groups[grp]["amount"],
                    "is_group_row": 1,
                }
            )

    total_net_row = {
        "row_label": _("Чистий фінансовий результат"),
        "indent": 1,
        "is_total": 1,
        "bold": 1,
        "amount": total_net,
        "net_result": total_net,
        "share": percent(total_net, total_income),
    }
    if total_net < 0:
        total_net_row["negative"] = 1
    rows.append(total_net_row)

    return rows


def calculate_periods(filters):
    """{period key: lines} for every period of the periodicity plus «total» over the whole range."""
    from beeone_app.finance.report.profit_and_loss.calc import period_parts

    result = {"total": calculate(filters)}
    for key, _label, period_from, period_to in period_parts(filters):
        result[key] = calculate(frappe._dict(filters, period_from=period_from, period_to=period_to))
    return result


def row_key(row):
    return (
        row.get("business_line"),
        row.get("result_group"),
        row.get("income_expense_item"),
        row["row_label"],
        row.get("indent"),
    )


def build_data(filters):
    """Rows of the whole range («Всього» and indicators) with period columns for Financial Result source."""
    per_period = {key: build_rows(lines) for key, lines in calculate_periods(filters).items()}
    total_rows = per_period.pop("total", [])
    if not total_rows:
        return []
    data = [dict(row, total=row.get("amount")) for row in total_rows]
    index = {row_key(row): row for row in data}
    for key, rows in per_period.items():
        for row in rows:
            target = index.get(row_key(row))
            if target is None:
                target = index[row_key(row)] = dict(
                    row_label=row["row_label"],
                    indent=row.get("indent"),
                    business_line=row.get("business_line"),
                    result_group=row.get("result_group"),
                    is_line_row=row.get("is_line_row"),
                    is_group_row=row.get("is_group_row"),
                    is_total=row.get("is_total"),
                    bold=row.get("bold"),
                )
                data.append(target)
            target[f"period_{key}"] = row.get("amount")
            target[f"share_{key}"] = row.get("share")
            target[f"margin_{key}"] = row.get("margin")
            if row.get("negative"):
                target[f"negative_{key}"] = 1
    return data


def compare_sources(filters=None):
    """Compare net financial result between «Доходи і витрати» and «Фінансовий результат» for closed months (FIN-364).

    Returns a list of discrepancies with business line title and diff:
    [{"business_line": bl, "business_line_title": title, "title": title,
      "income_expense": ie_net, "financial_result": fr_net, "diff": diff}]
    Returns [] when all lines match.
    """
    from frappe.utils import get_last_day

    from beeone_app.finance.choice import month_starts, report_organizations
    from beeone_app.finance.report.profit_and_loss.calc import calculate as calculate_ie
    from beeone_app.finance.report.profit_and_loss.profit_and_loss import default_period

    filters = frappe._dict(filters or {})
    if not (filters.get("period_from") and filters.get("period_to")):
        p_from, p_to = default_period()
        filters.period_from = filters.get("period_from") or p_from
        filters.period_to = filters.get("period_to") or p_to

    organizations = report_organizations(filters.get("organization"))
    months = month_starts(filters.period_from, filters.period_to)

    closed_months_list = []
    for m in months:
        for org in organizations:
            if is_closed(org, m):
                closed_months_list.append((org, m))

    if not closed_months_list:
        return []

    ie_by_line = {}
    fr_by_line = {}
    titles = {}

    for org, m in closed_months_list:
        m_start = str(m)
        m_end = str(get_last_day(m))
        m_filters = frappe._dict(
            filters,
            period_from=m_start,
            period_to=m_end,
            organization=org,
            source="Доходи і витрати",
            allocate_indirect=1,
        )
        ie_lines = calculate_ie(m_filters)
        for bl, data in ie_lines.items():
            titles[bl] = data.get("title") or bl
            line_net = flt(sum(i["sign"] * i["amount"] for i in data.get("items", [])), AMOUNT_PRECISION)
            ie_by_line[bl] = flt(ie_by_line.get(bl, 0.0) + line_net, AMOUNT_PRECISION)

    fr_lines = calculate(frappe._dict(filters, source="Фінансовий результат"))
    for bl, data in fr_lines.items():
        titles[bl] = data.get("title") or bl
        fr_by_line[bl] = flt(data.get("net_result", 0.0), AMOUNT_PRECISION)

    all_lines = sorted(set(ie_by_line) | set(fr_by_line), key=lambda x: titles.get(x, x))
    discrepancies = []
    for bl in all_lines:
        ie_net = flt(ie_by_line.get(bl, 0.0), AMOUNT_PRECISION)
        fr_net = flt(fr_by_line.get(bl, 0.0), AMOUNT_PRECISION)
        diff = flt(ie_net - fr_net, AMOUNT_PRECISION)
        if abs(diff) >= 0.01:
            title = titles.get(bl, bl)
            discrepancies.append(
                {
                    "business_line": bl,
                    "business_line_title": title,
                    "title": title,
                    "income_expense": ie_net,
                    "financial_result": fr_net,
                    "diff": diff,
                }
            )

    return discrepancies
