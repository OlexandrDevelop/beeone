# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Ф5 «Примітки до річної фінансової звітності» on the blank of 1С (fin_notes, the sheets of the sections I–XV) — every
section BeeOne has the data of, counted from the ledger for the year (whole thousands):

- I «Нематеріальні активи» and II «Основні засоби» by the groups of the form (the subaccounts 121…127, 100…117):
  the cost and the wear at the start, received, disposed (the cost and its wear), the amortization of the year, at the
  end; the wear (133, 131, 132) of a group is the wear of its assets (the subconto «Необоротні активи»);
- III «Капітальні інвестиції» (15: the investments of the year and the balance at the end);
- V «Доходи і витрати» (the other incomes and expenses of the classes 7 and 9 without the closing to 79) and the cash
  at the end (30, 31, 33, 35);
- VII «Забезпечення і резерви» (47x, 38: start, made, used, reversed to 719, end), VIII «Запаси» (the balances of 20…28),
  IX «Дебіторська заборгованість» (36, 37 at the end; the bad debts written off, the shortages and losses), the profit tax
  (981, the deferred tax assets 17 and liabilities 54), XIII the amortization of the year.
The investments (14), the construction contracts, the biological assets (XIV, XV) — no data in BeeOne: empty.
"""

from frappe.utils import add_days, getdate

import frappe

from beeone_app.tax_reporting.blanks import render
from beeone_app.tax_reporting.blanks.forms import fin_common as fc
from beeone_app.tax_reporting.forms import common as c
from beeone_app.tax_reporting.forms import notes

INTANGIBLE_GROUPS = {"010": ["121"], "020": ["122"], "030": ["123"], "040": ["124"], "050": ["125"], "070": ["127", "12"]}
FIXED_GROUPS = {"100": ["101"], "105": ["100"], "110": ["102"], "120": ["103"], "130": ["104"], "140": ["105"],
                "150": ["106"], "160": ["107"], "170": ["108"], "180": ["109", "10"], "190": ["111"], "200": ["112"],
                "210": ["113"], "220": ["114"], "230": ["115"], "240": ["116"], "250": ["117", "11"]}
CAPITAL_GROUPS = {"280": ["151"], "290": ["152"], "300": ["153"], "310": ["154"], "320": ["155"]}
# V: (income accounts, expense accounts) of the lines
INCOMES_EXPENSES = {
    "440": (["713"], []), "450": (["714"], ["945"]), "460": (["712"], ["943"]), "470": (["715"], ["948"]),
    "490": (["716", "717", "719"], ["941", "942", "944", "946", "947", "949"]), "491": ([], ["944"]), "492": ([], ["947"]),
    "500": (["721"], ["961"]), "510": (["722"], ["962"]), "520": (["723"], ["963"]), "530": (["731"], []),
    "540": ([], ["951"]), "550": ([], []), "560": (["732", "733"], ["952"]), "570": (["741"], ["971"]),
    "590": (["742"], ["972", "975"]), "600": (["744"], ["974"]), "610": (["745"], []), "620": ([], ["976"]),
    "630": (["746"], ["977"]),
}
CASH = {"640": ["301", "302"], "650": ["311", "312"], "660": ["313", "314", "315"], "670": ["333", "334"], "680": ["35"]}
PROVISIONS = {"710": ["471"], "720": ["472"], "730": ["473"], "740": ["474"], "750": ["475"], "775": ["38"]}


# ---------------------------------------------------------------- the ledger


def _sql(where, values):
    return frappe.db.sql(f"select coalesce(sum(amount), 0) from `tabLedger Entry` where {where}", values)[0][0] or 0


def _like(column, prefixes):
    return "(" + " or ".join(f"{column} like %s" for _ in prefixes) + ")", [f"{p}%" for p in prefixes]


def _exact(column, accounts):
    """The accounts of the group: the subaccount itself and its subaccounts; a bare account («12») only the entries on it."""
    parts, values = [], []
    for a in accounts:
        if len(a) <= 2:
            parts.append(f"{column} = %s")
            values.append(a)
        else:
            parts.append(f"{column} like %s")
            values.append(f"{a}%")
    return "(" + " or ".join(parts) + ")", values


def flow(org, d1, d2, dr=None, cr=None, not_dr=None, not_cr=None, dr_assets=None, cr_assets=None, exact=False):
    where, values = ["organization = %s", "posting_date between %s and %s"], [org, getdate(d1), getdate(d2)]
    pick = _exact if exact else _like
    for column, prefixes, negate in (("account_dr", dr, False), ("account_cr", cr, False),
                                     ("account_dr", not_dr, True), ("account_cr", not_cr, True)):
        if prefixes:
            cond, more = (pick if not negate else _like)(column, prefixes)
            where.append(f"not {cond}" if negate else cond)
            values += more
    for side, assets in (("dr", dr_assets), ("cr", cr_assets)):
        if assets is not None:
            if not assets:
                return 0
            where.append(f"subconto_{side}_1 in %s")
            values.append(tuple(assets))
    return fc.dec(_sql(" and ".join(where), values))


def balance(org, on, accounts, assets=None, exact=False):
    """The debit balance of the accounts at the end of the day (of the assets when given)."""
    start = getdate("1900-01-01")
    return flow(org, start, on, dr=accounts, dr_assets=assets, exact=exact) - flow(org, start, on, cr=accounts,
                                                                                  cr_assets=assets, exact=exact)


def assets_of(org, on, accounts, exact=False):
    """The assets (the subconto «Необоротні активи») ever debited to the accounts."""
    cond, values = (_exact if exact else _like)("account_dr", accounts)
    return [r[0] for r in frappe.db.sql(
        f"""select distinct subconto_dr_1 from `tabLedger Entry` where organization = %s and posting_date <= %s
            and subconto_dr_kind_1 = 'fixed_asset' and {cond}""", [org, getdate(on), *values]) if r[0]]


# ---------------------------------------------------------------- the sections


def _movement(org, d1, d2, gross, wear, exact):
    """The columns 3…15 of a group of НА / ОЗ in hryvnias."""
    before = add_days(d1, -1)
    assets = assets_of(org, d2, gross, exact)
    v = {
        3: balance(org, before, gross, exact=exact),
        4: -balance(org, before, wear, assets),
        5: flow(org, d1, d2, dr=gross, not_cr=gross, exact=exact),
        8: flow(org, d1, d2, cr=gross, not_dr=gross, exact=exact),
        # the impairment (Дт 972 Кт 13x) and its reversal (Дт 13x Кт 742) are not the depreciation and not the disposal: column 11
        9: flow(org, d1, d2, dr=wear, not_cr=[*wear, "742"], dr_assets=assets),
        10: flow(org, d1, d2, cr=wear, not_dr=[*wear, "972"], cr_assets=assets),
        11: (flow(org, d1, d2, cr=wear, dr=["972"], cr_assets=assets)
             - flow(org, d1, d2, dr=wear, cr=["742"], dr_assets=assets)),
        14: balance(org, d2, gross, exact=exact),
        15: -balance(org, d2, wear, assets),
    }
    return v


def assets_section(org, d1, d2, groups, total_row, total_gross, wear):
    out = {}
    totals = {}
    for row, accounts in groups.items():
        v = _movement(org, d1, d2, accounts, wear, exact=True)
        for column, value in v.items():
            out[f"П{row}_{column}"] = value
    v = _movement(org, d1, d2, total_gross, wear, exact=False)
    for column, value in v.items():
        totals[f"П{total_row}_{column}"] = value
    return {**out, **totals}


def other_sections(org, d1, d2):
    out = {}
    before = add_days(d1, -1)
    # III. Капітальні інвестиції
    for row, accounts in {**CAPITAL_GROUPS, "340": ["15"]}.items():
        out[f"П{row}_3"] = flow(org, d1, d2, dr=accounts, not_cr=["15"])
        out[f"П{row}_4"] = balance(org, d2, accounts)
    # V. Доходи і витрати (without the closing of the period to 79 and the VAT of the incomes)
    for row, (incomes, expenses) in INCOMES_EXPENSES.items():
        if incomes:
            out[f"П{row}_3"] = (flow(org, d1, d2, cr=incomes, not_dr=["79"])
                                - flow(org, d1, d2, dr=incomes, not_cr=["79"]))
        if expenses:
            out[f"П{row}_4"] = (flow(org, d1, d2, dr=expenses, not_cr=["79"])
                                - flow(org, d1, d2, cr=expenses, not_dr=["79"]))
    # the general «73» (interest, other financial incomes on the account itself) — other financial incomes
    out["П560_3"] = out.get("П560_3", 0) + (flow(org, d1, d2, cr=["73"], not_dr=["79"], exact=True)
                                            - flow(org, d1, d2, dr=["73"], not_cr=["79"], exact=True))
    total = 0
    for row, accounts in CASH.items():
        out[f"П{row}_3"] = balance(org, d2, accounts)
        total += out[f"П{row}_3"]
    out["П690_3"] = total
    # VII. Забезпечення і резерви
    sums = {k: 0 for k in range(3, 10)}
    for row, accounts in PROVISIONS.items():
        reversed_ = flow(org, d1, d2, dr=accounts, cr=["719"])
        v = {3: -balance(org, before, accounts), 4: flow(org, d1, d2, cr=accounts, not_dr=accounts),
             6: flow(org, d1, d2, dr=accounts, not_cr=accounts) - reversed_, 7: reversed_, 9: -balance(org, d2, accounts)}
        for column, value in v.items():
            out[f"П{row}_{column}"] = value
            sums[column] += value
    for column, value in sums.items():
        out[f"П780_{column}"] = value
    # VIII. Запаси
    stock_total = 0
    for row, _title, accounts in notes.STOCK_LINES:
        out[f"П{row}_3"] = balance(org, d2, accounts)
        stock_total += out[f"П{row}_3"]
    out["П920_3"] = stock_total
    # IX. Дебіторська заборгованість, нестачі, податок на прибуток
    # the receivables as the balance counts them (the debit balances by the debtors, lines 1125 and 1155 of Ф1)
    from beeone_app.ledger.report.balance_sheet_f1.balance_sheet_f1 import F1_LINES
    from beeone_app.ledger.report.balance_sheet_f1.formulas import evaluate_columns

    f1 = evaluate_columns(F1_LINES, org, d2)
    out["П940_3"] = fc.dec(f1["1125"]["closing"])
    out["П950_3"] = fc.dec(f1["1155"]["closing"])
    out["П951"] = flow(org, d1, d2, dr=["38", "944"], cr=["36", "37"])
    out["П960_3"] = flow(org, d1, d2, dr=["947"], not_cr=["79"])
    out["П1210_3"] = flow(org, d1, d2, dr=["981"], not_cr=["79"])
    out["П1220_3"] = balance(org, before, ["17"])
    out["П1225_3"] = balance(org, d2, ["17"])
    out["П1230_3"] = -balance(org, before, ["54"])
    out["П1235_3"] = -balance(org, d2, ["54"])
    out["П1241_3"] = out["П1210_3"]
    out["П1242_3"] = out["П1220_3"] - out["П1225_3"]
    out["П1243_3"] = out["П1235_3"] - out["П1230_3"]
    out["П1240_3"] = out["П1241_3"] + out["П1242_3"] + out["П1243_3"]
    # XIII. Використання амортизаційних відрахувань
    out["П1300_3"] = flow(org, d1, d2, cr=["13"], not_dr=["13"])
    return out


def cells(doc):
    """{cell of the blank: hryvnias} of all the sections."""
    org = doc.organization
    d1, d2 = fc.report_period(doc)
    out = {}
    out.update(assets_section(org, d1, d2, INTANGIBLE_GROUPS, "080", ["12"], ["133"]))
    out.update(assets_section(org, d1, d2, FIXED_GROUPS, "260", ["10", "11"], ["131", "132"]))
    out.update(other_sections(org, d1, d2))
    return out


def pages(doc, head):
    blank = render.load("fin_notes")
    if not blank or not blank.get("sheets"):
        return []
    data = cells(doc)
    out = []
    # the sheets of the sections I…XV (the last sheet of 1С — «Податкові різниці» of the ПСБО — is not a part of Ф5)
    for n, raw in enumerate(blank["sheets"][:9]):
        sheet = fc.prepare(raw)
        values = fc.header(doc, head, sheet)
        if "ПериодОтчета" in sheet["names"]:
            values["ПериодОтчета"] = f"{getdate(doc.period_to).year} рік"
        for name, value in data.items():
            cell = fc.visible(sheet, name, "_" + name)
            if cell:
                values[cell] = fc.amount(c.thousands(value), 0)
        out.append((sheet, values, {}))
    return out
