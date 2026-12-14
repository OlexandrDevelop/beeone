# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Консолідована фінансова звітність групи (НП(С)БО 2 / МСФЗ 10): Ф1-к «Консолідований баланс», Ф2-к «Консолідований
звіт про фінансові результати», Ф3-к «Консолідований звіт про рух грошових коштів», Ф4-к «Консолідований звіт про
власний капітал» (docs/звітність/консолідована-звітність.md).

The group is the parent organization of the report and every organization whose «Материнська організація» is it. The
lines of every organization are counted by the functions of the single statements (the balance formulas, the lines of
Ф2, cash_flow.compute, equity.matrix) and added line by line; then the intragroup items are excluded — a counterparty
that represents an organization of the group (Counterparty.own_organization, the «Контрагент
організації» of the organization):

- Ф1: the balances by such counterparties of 361 (1125), 377 and 685 (1155 debit, 1690 credit) and 631 (1615) — the
  same balances by counterparty and contract the balance takes (formulas._expansion_key);
- Ф2: the sales to such counterparties (Кт 70 Дт 36 less the VAT of the same documents, Дт 70 Кт 64) out of the
  revenue 2000 and the same amount out of the cost of sales 2050 (the buyer resells at the intragroup price).

- the unrealized profit in the stock (НП(С)БО 2 р. II п. 4): the stock of a member bought from another organization of
  the group (Item Batch.supplier is such a counterparty) is lessened by the intragroup markup — the margin of the seller
  on its sales to that buyer — out of 1104 (so 1100) and out of 1420; in Ф2 the change of it over the period is added to
  the cost of sales 2050;
- the non-controlling owners (п. 5): the share of the parent is Organization.consolidation_share (empty — 100 %); the
  rest of the equity of a subsidiary (less the unrealized profit of its own sales) is 1490 of Ф1-к and is taken out of
  1420, the same share of its net result is 2470 (profit) or 2480 (loss) of Ф2-к.

The investments of the parent against the capital of the subsidiaries (п. 4(1)) are not excluded: the chart of accounts
has no account 14. The totals are counted again from the rounded lines as the single forms round them. Thousands.
"""

from decimal import Decimal

import frappe
from frappe.utils import add_years, getdate

from beeone_app.tax_reporting.forms import cash_flow, equity
from beeone_app.tax_reporting.forms import common as c

F1K, F2K, F3K, F4K = "Ф1-к", "Ф2-к", "Ф3-к", "Ф4-к"  # view.SECTION_TITLES
ZERO = Decimal(0)
# the account of the settlements -> (the line of a debit balance, the line of a credit balance) excluded in the group
INTRAGROUP_ACCOUNTS = {"361": ("1125", None), "631": (None, "1615"), "377": ("1155", "1690"), "685": ("1155", "1690")}
MINORITY = "Частка неконтрольованих власників розраховується за часткою володіння материнської організації"
MINORITY_LINES = {"profit": "2470", "loss": "2480"}  # Ф2-к: the share of the non-controlling owners in the net result


def _d(value):
    return Decimal(str(value or 0))


# ---------------------------------------------------------------- the group


def group(organization):
    """[the parent, the subsidiaries in the order of their names]."""
    children = frappe.get_all("Organization", filters={"consolidation_parent": organization}, pluck="name",
                              order_by="name asc")
    return [organization, *[o for o in children if o != organization]]


def group_counterparties(members):
    """The counterparties that are the organizations of the group: Counterparty.own_organization is virtual, the
    organization whose «Контрагент організації» (own_counterparty) it is (counterparties.codes.own_organization_of)."""
    found = frappe.get_all("Organization", filters={"name": ["in", list(members)], "own_counterparty": ["is", "set"]},
                           pluck="own_counterparty")
    return {name for name in found if name}


def share_of(member):
    """The share of the parent in the capital of `member`, 0..1: the parent itself — 1, a subsidiary without the share
    given — 1 as well."""
    parent, share = frappe.db.get_value("Organization", member, ["consolidation_parent", "consolidation_share"])
    return min(max(_d(share), ZERO), Decimal(100)) / 100 if parent and share else Decimal(1)


def _own_counterparties(members):
    """{counterparty: organization} of the organizations of the group."""
    rows = frappe.get_all("Organization", filters={"name": ["in", list(members)], "own_counterparty": ["is", "set"]},
                          fields=["name", "own_counterparty"])
    return {r["own_counterparty"]: r["name"] for r in rows}


def intragroup_margin(seller, buyer_counterparty, day):
    """The share of the margin in the price of the sales of `seller` to the buyer up to the day: (net sales − cost) /
    net sales over the documents that wrote the cost (Дт 90 Кт 2) — the intragroup markup."""
    sales = frappe.db.sql(
        """select registrar_type, registrar, coalesce(sum(amount), 0) from `tabLedger Entry`
           where organization = %(org)s and posting_date <= %(day)s and account_dr like '36%%' and account_cr like '70%%'
             and ((subconto_dr_kind_1 = 'counterparty' and subconto_dr_1 = %(cp)s)
               or (subconto_dr_kind_2 = 'counterparty' and subconto_dr_2 = %(cp)s)
               or (subconto_dr_kind_3 = 'counterparty' and subconto_dr_3 = %(cp)s))
           group by registrar_type, registrar""", {"org": seller, "day": getdate(day), "cp": buyer_counterparty})
    revenue = cost = ZERO
    for registrar_type, registrar, gross in sales:
        args = (seller, getdate(day), registrar_type, registrar)
        spent = _d(frappe.db.sql(
            """select coalesce(sum(amount), 0) from `tabLedger Entry`
               where organization = %s and posting_date <= %s and registrar_type = %s and registrar = %s
                 and account_dr like '90%%' and account_cr like '2%%'""", args)[0][0])
        if spent <= 0:
            continue
        vat = _d(frappe.db.sql(
            """select coalesce(sum(amount), 0) from `tabLedger Entry`
               where organization = %s and posting_date <= %s and registrar_type = %s and registrar = %s
                 and account_dr like '70%%' and account_cr like '64%%'""", args)[0][0])
        revenue += _d(gross) - vat
        cost += spent
    return min(max((revenue - cost) / revenue, ZERO), Decimal(1)) if revenue > 0 else ZERO


def unrealized_profit(members, day):
    """({seller: hryvnias}, total) — the intragroup markup in the stock the members hold on the day: the balance of
    the register «Stock» by the batches whose supplier is the counterparty of another organization of the group, times
    the margin of that seller on its sales to the holder."""
    own = _own_counterparties(members)
    batches = {b["name"]: b["supplier"] for b in frappe.get_all(
        "Item Batch", filters={"supplier": ["in", list(own)]}, fields=["name", "supplier"])} if own else {}
    by_seller = {}
    if not batches:
        return by_seller, ZERO
    holders = {org: cp for cp, org in own.items()}
    for holder in members:
        rows = frappe.db.sql(
            """select batch, coalesce(sum(amount), 0) from `tabStock`
               where organization = %s and posting_date <= %s and batch in %s group by batch""",
            (holder, getdate(day), tuple(batches)))
        for batch, amount in rows:
            seller = own[batches[batch]]
            if seller == holder or _d(amount) <= 0 or holder not in holders:
                continue
            markup = _d(amount) * intragroup_margin(seller, holders[holder], day)
            by_seller[seller] = by_seller.get(seller, ZERO) + markup
    return by_seller, sum(by_seller.values(), ZERO)


def f1k_lines():
    """The lines of Ф1 with 1490 «Неконтрольована частка» before 1495, which includes it."""
    from beeone_app.ledger.report.balance_sheet_f1.balance_sheet_f1 import F1_LINES

    out = []
    for line in F1_LINES:
        if str(line[0]) == "1495":
            out.append(("1490", "Неконтрольована частка", "СК(490)", *line[3:]))  # not a total: taken from `total`
            line = (*line[:2], f"{line[2]} + [1490]", *line[3:])
        out.append(tuple(line))
    return out


# ---------------------------------------------------------------- Ф1-к


def intragroup_balances(organization, counterparties, on_date):
    """{line: hryvnias} of the balances of `organization` with the counterparties of the group on the day: the debit
    (credit) balance by counterparty and contract of the account, as the balance counts its line."""
    from beeone_app.ledger.queries import entry_balances
    from beeone_app.ledger.report.balance_sheet_f1.formulas import _expansion_key, _kinds_for

    out = {}
    if not counterparties:
        return out
    all_accounts = frappe.get_all("Ledger Account", pluck="name")
    for prefix, (debit_line, credit_line) in INTRAGROUP_ACCOUNTS.items():
        accounts = [a for a in all_accounts if a.startswith(prefix)]
        groups = {}
        for row in entry_balances(organization, accounts, getdate(on_date)) if accounts else []:
            if not row["account"].startswith(prefix):
                continue
            key = _expansion_key(row, _kinds_for(row["account"]))
            groups[key] = groups.get(key, ZERO) + _d(row["amount"])
        for key, amount in groups.items():
            if not any(kind == "counterparty" and sub in counterparties for kind, sub in key):
                continue
            line = debit_line if amount > 0 else credit_line if amount < 0 else None
            if line:
                out[line] = out.get(line, ZERO) + abs(amount)
    return out


def balance(organization, report_date):
    """({code: {"opening", "closing"}} in whole thousands, {line: {"opening", "closing"}} excluded, hryvnias); the
    unrealized profit in the stock is excluded from the line 1100."""
    from beeone_app.ledger.report.balance_sheet_f1.balance_sheet_f1 import F1_LINES
    from beeone_app.ledger.report.balance_sheet_f1.formulas import evaluate_columns, opening_date
    from beeone_app.ledger.report.balance_sheet_f1.rounding import THOUSAND_UAH, round_columns

    members = group(organization)
    counterparties = group_counterparties(members)
    total = {"1490": {"opening": ZERO, "closing": ZERO}}
    equity = {}
    for member in members:
        for code, values in evaluate_columns(F1_LINES, member, report_date).items():
            row = total.setdefault(code, {"opening": ZERO, "closing": ZERO})
            for column in row:
                row[column] += _d(values[column])
            if code == "1495":
                equity[member] = {column: _d(values[column]) for column in row}
    excluded = {}
    for column, day in (("opening", opening_date(report_date)), ("closing", getdate(report_date))):
        for member in members:
            for line, amount in intragroup_balances(member, counterparties, day).items():
                excluded.setdefault(line, {"opening": ZERO, "closing": ZERO})[column] += amount
                total[line][column] -= amount
        by_seller, unrealized = unrealized_profit(members, day)
        if unrealized:
            excluded.setdefault("1100", {"opening": ZERO, "closing": ZERO})[column] += unrealized
            for code in ("1104", "1100", "1195", "1300", "1420", "1495", "1900"):
                total[code][column] -= unrealized
        minority = sum(((1 - share_of(m)) * (equity[m][column] - by_seller.get(m, ZERO))
                        for m in members if m != organization), ZERO)
        total["1490"][column] += minority
        total["1420"][column] -= minority
    return round_columns(f1k_lines(), total, THOUSAND_UAH), excluded


# ---------------------------------------------------------------- Ф2-к


def intragroup_sales(organization, counterparties, date_from, date_to):
    """The net revenue of the sales of `organization` to the counterparties of the group in the period: Кт 70 Дт 36
    by such a counterparty less the VAT of the same documents (Дт 70 Кт 64)."""
    if not counterparties:
        return ZERO
    names = tuple(counterparties)
    by_counterparty = " or ".join(f"(subconto_dr_kind_{n} = 'counterparty' and subconto_dr_{n} in %(cps)s)" for n in (1, 2, 3))
    values = {"org": organization, "d1": getdate(date_from), "d2": getdate(date_to), "cps": names}
    sales = frappe.db.sql(
        f"""select registrar_type, registrar, coalesce(sum(amount), 0) from `tabLedger Entry`
            where organization = %(org)s and posting_date between %(d1)s and %(d2)s
              and account_dr like '36%%' and account_cr like '70%%' and ({by_counterparty})
            group by registrar_type, registrar""", values)
    gross = sum((_d(r[2]) for r in sales), ZERO)
    vat = ZERO
    for registrar_type, registrar, _amount in sales:
        vat += _d(frappe.db.sql(
            """select coalesce(sum(amount), 0) from `tabLedger Entry`
               where organization = %s and posting_date between %s and %s and registrar_type = %s and registrar = %s
                 and account_dr like '70%%' and account_cr like '64%%'""",
            (organization, values["d1"], values["d2"], registrar_type, registrar))[0][0])
    return gross - vat


def results(organization, report_date):
    """({code: {"current", "previous"}} in whole thousands, {"current", "previous"}: the intragroup sales, hryvnias)."""
    from beeone_app.ledger.report.income_statement_f2 import income_statement_f2 as f2
    from beeone_app.ledger.report.income_statement_f2.rounding import THOUSAND_UAH, round_column

    members = group(organization)
    counterparties = group_counterparties(members)
    raw = {"current": {}, "previous": {}}
    net = {"current": {}, "previous": {}}
    for member in members:
        rows = f2.section1_rows(member, getdate(report_date))
        by_code = {r["line_code"]: r for r in rows}
        more, _warn = f2.section2_3_rows(member, getdate(report_date), {k: r["current"] for k, r in by_code.items()},
                                         {k: r["previous"] for k, r in by_code.items()})
        for column in net:
            net[column][member] = _d(by_code["2350"][column]) - _d(by_code["2355"][column])
        for row in rows + more:
            for column in raw:
                raw[column][row["line_code"]] = raw[column].get(row["line_code"], ZERO) + _d(row[column])
    current_from, current_to, previous_from, previous_to = f2.period_range(getdate(report_date))
    sales = {}
    kept = {}

    def held(day):
        if day not in kept:
            kept[day] = unrealized_profit(members, day)
        return kept[day][0]

    for column, d1, d2 in (("current", current_from, current_to), ("previous", previous_from, previous_to)):
        sales[column] = sum((intragroup_sales(m, counterparties, d1, d2) for m in members), ZERO)
        # the markup left in the stock at the end of the period less that at its start raises the cost of sales
        start = add_years(d2, -1)
        grown = {m: held(d2).get(m, ZERO) - held(start).get(m, ZERO) for m in members}
        raw[column]["2000"] = raw[column].get("2000", ZERO) - sales[column]
        raw[column]["2050"] = raw[column].get("2050", ZERO) - sales[column] + sum(grown.values(), ZERO)
        minority = sum(((1 - share_of(m)) * (net[column][m] - grown[m]) for m in members if m != organization), ZERO)
        raw[column][MINORITY_LINES["profit"]] = max(minority, ZERO)
        raw[column][MINORITY_LINES["loss"]] = max(-minority, ZERO)
    columns = {column: round_column(values, THOUSAND_UAH) for column, values in raw.items()}
    return {code: {column: columns[column][code] for column in columns} for code in columns["current"]}, sales


def result_titles():
    """{code: title} of the lines of Ф2 (sections I–III)."""
    from beeone_app.ledger.data.f2_lines_section1 import F2_SECTION1_LINES
    from beeone_app.ledger.data.f2_lines_section2_3 import F2_SECTION2_LINES, F2_SECTION3_LINES

    titles = {line[0]: line[1] for line in F2_SECTION1_LINES + F2_SECTION2_LINES + F2_SECTION3_LINES}
    titles[MINORITY_LINES["profit"]] = "Чистий прибуток, що належить неконтрольованій частці"
    titles[MINORITY_LINES["loss"]] = "Чистий збиток, що належить неконтрольованій частці"
    return titles


# ---------------------------------------------------------------- Ф3-к, Ф4-к


def cash_flows(organization, date_from, date_to):
    """{line: thousands} of Ф3 added over the group."""
    out = {}
    for member in group(organization):
        for code, value in cash_flow.compute(member, date_from, date_to).items():
            out[code] = out.get(code, 0) + value
    return out


def equity_matrix(organization, date_from, date_to):
    """{row: {column: thousands}} of Ф4 added over the group."""
    out = {}
    for member in group(organization):
        for code, row in equity.matrix(member, date_from, date_to).items():
            target = out.setdefault(code, {})
            for key, value in row.items():
                target[key] = target.get(key, 0) + value
    return out


def previous_year(date_from, date_to):
    return add_years(getdate(date_from), -1), add_years(getdate(date_to), -1)


# ---------------------------------------------------------------- the report


def execute(filters=None):
    f = frappe._dict(filters or {})
    data = []
    f1, _excluded = balance(f.organization, f.date_to)
    for line in f1k_lines():
        code = str(line[0])
        data.append({"line_code": code, "line_name": line[1], "opening": float(f1[code]["opening"]),
                     "closing": float(f1[code]["closing"]), "section": F1K})
    f2, _sales = results(f.organization, f.date_to)
    titles = result_titles()
    for code, title in titles.items():
        if code in f2:
            data.append(c.line(code, title, float(f2[code]["current"]), F2K))
    flows = cash_flows(f.organization, f.date_from, f.date_to)
    data += [c.line(code, title, flows.get(code, 0), F3K) for _section, code, title in cash_flow.LINES]
    m = equity_matrix(f.organization, f.date_from, f.date_to)
    data += [c.line(code, title, m[code]["total"], F4K) for code, title in equity.ROWS]
    return c.COLUMNS, data


def run_controls(filters):
    f = frappe._dict(filters or {})
    members = group(f.organization)
    f1, excluded = balance(f.organization, f.date_to)
    _f2, sales = results(f.organization, f.date_to)
    gone = sum((v["closing"] for v in excluded.values()), ZERO)
    diff = f1["1300"]["closing"] - f1["1900"]["closing"]
    unset = [m for m in members[1:] if not frappe.db.get_value("Organization", m, "consolidation_share")]
    return [
        c.check("ФК-1", MINORITY, not unset, "Не вказано частку володіння для: " + ", ".join(unset)
                + " — вважається 100 %, частка неконтрольованих власників не виділяється", warning=True),
        c.check("ФК-2", "До групи входять дочірні організації", len(members) > 1,
                "Немає організацій, у яких ця організація вказана материнською: звіт дорівнює звітності однієї "
                "організації", warning=True),
        c.check("ФК-3", "Консолідований баланс: актив дорівнює пасиву (1300 = 1900)", diff == 0,
                f"Різниця {diff} тис. грн: внутрішньогрупові залишки сторін не збігаються", warning=True),
        c.check("ФК-5", "Інвестиції материнської організації проти капіталу дочірніх вилучено", len(members) == 1,
                "Не вилучаються: у плані рахунків немає рахунку 14 (НП(С)БО 2 р. II п. 4(1))", warning=True),
        c.check("ФК-4", f"Виключено внутрішньогрупових залишків {c.thousands(gone)} тис. грн і продажів "
                f"{c.thousands(sales['current'])} тис. грн", True),
    ]
