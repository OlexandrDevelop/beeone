# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Ф4 «Звіт про власний капітал» (НП(С)БО 1, 1С: РегламентированныйОтчетОСобственномКапитале).

The columns are the equity accounts (40 зареєстрований, 41 дооцінки, 42 додатковий, 43 резервний, 44 нерозподілений
прибуток, 46 неоплачений, 45 вилучений — the last two with a minus); the rows are the balance at the start and the end
of the year and the changes found by the corresponding accounts; what the named rows do not explain is «Інші зміни»
(4290), so the end always agrees with the start and the changes. The turnovers of the operations marked
«Зміна облікової політики» / «Виправлення помилки» (П(С)БО 6 п. 4, 8–9; the field equity_change_kind of the ledger
entry) go to 4005 / 4010 and nowhere else; 4095 = 4000 + 4005 + 4010 + 4090 and 4300 = 4095 + 4295. The table of the form is the appendix «Ф4»; the lines
give the column «Разом». Thousands of hryvnias.
"""

import frappe
from frappe.utils import add_days, flt, getdate

from beeone_app.tax_reporting.forms import common as c

COLUMNS_EQ = [("registered", "40", "Зареєстрований капітал"), ("revaluation", "41", "Капітал у дооцінках"),
              ("additional", "42", "Додатковий капітал"), ("reserve", "43", "Резервний капітал"),
              ("retained", "44", "Нерозподілений прибуток"), ("unpaid", "46", "Неоплачений капітал"),
              ("withdrawn", "45", "Вилучений капітал")]
CASH_AND_OTHER = None  # any corresponding account
ROWS = [("4000", "Залишок на початок року"), ("4005", "Коригування: зміна облікової політики"),
        ("4010", "Коригування: виправлення помилок"), ("4090", "Коригування: інші зміни"),
        ("4095", "Скоригований залишок на початок року"), ("4100", "Чистий прибуток (збиток) за звітний період"),
        ("4111", "Дооцінка (уцінка) необоротних активів"), ("4200", "Виплати власникам (дивіденди)"),
        ("4205", "Спрямування прибутку до зареєстрованого капіталу"), ("4210", "Відрахування до резервного капіталу"),
        ("4240", "Внески учасників: внески до капіталу"), ("4245", "Погашення заборгованості з капіталу"),
        ("4260", "Вилучення капіталу: викуп частки"), ("4290", "Інші зміни в капіталі"),
        ("4295", "Разом змін у капіталі"), ("4300", "Залишок на кінець року")]


POLICY, ERROR = "Policy Change", "Error Correction"
ADJUSTMENT_ROWS = {"4005": POLICY, "4010": ERROR}


def _turnover(org, d1, d2, dr, cr, kind=None):
    """The turnover Дт dr Кт cr of the unmarked entries (kind None) or of the entries marked with the kind."""
    sql, values = ["organization = %s and posting_date between %s and %s"], [org, d1, d2]
    for col, prefixes in (("account_dr", dr), ("account_cr", cr)):
        if prefixes:
            cond, more = c._like(prefixes)
            sql.append(f"({cond.format(col=col)})")
            values += more
    sql.append("equity_change_kind = %s" if kind else "coalesce(equity_change_kind, '') = ''")
    if kind:
        values.append(kind)
    return flt(frappe.db.sql(f"select coalesce(sum(amount), 0) from `tabLedger Entry` where {' and '.join(sql)}",
                             values)[0][0])


def _credit_net(org, d1, d2, account, corr, kind=None):
    """The increase of the equity account by the corresponding one: Кт account Дт corr − Дт account Кт corr."""
    return _turnover(org, d1, d2, corr, [account], kind) - _turnover(org, d1, d2, [account], corr, kind)


def matrix(organization, date_from, date_to) -> dict:
    """{row: {column key: thousands}}."""
    d1, d2 = getdate(date_from), getdate(date_to)
    before = add_days(d1, -1)
    out = {code: {} for code, _t in ROWS}
    for key, account, _title in COLUMNS_EQ:
        start = -c.balance(organization, [account], before)
        end = -c.balance(organization, [account], d2)
        moves = {
            "4005": _credit_net(organization, d1, d2, account, None, POLICY),
            "4010": _credit_net(organization, d1, d2, account, None, ERROR),
            "4090": 0,
            "4100": _credit_net(organization, d1, d2, account, ["79"]) if account == "44" else 0,
            "4111": _credit_net(organization, d1, d2, account, ["10", "11", "12", "13", "14"]) if account == "41" else 0,
            "4200": _credit_net(organization, d1, d2, account, ["67"]) if account == "44" else 0,
            "4205": _credit_net(organization, d1, d2, account, ["44"]) if account == "40"
            else _credit_net(organization, d1, d2, account, ["40"]) if account == "44" else 0,
            "4210": _credit_net(organization, d1, d2, account, ["44"]) if account == "43"
            else _credit_net(organization, d1, d2, account, ["43"]) if account == "44" else 0,
            "4240": _credit_net(organization, d1, d2, account, ["46"]) if account == "40"
            else _credit_net(organization, d1, d2, account, ["40"]) if account == "46" else 0,
            "4245": _credit_net(organization, d1, d2, account, ["30", "31", "33", "10", "20", "28", "37"]) if account == "46" else 0,
            "4260": _credit_net(organization, d1, d2, account, ["30", "31", "33", "67", "68"]) if account == "45" else 0,
        }
        moves = {k: c.thousands(v) for k, v in moves.items()}
        start_k, end_k = c.thousands(start), c.thousands(end)
        adjusted = start_k + moves["4005"] + moves["4010"] + moves["4090"]
        moves["4290"] = end_k - adjusted - sum(v for k, v in moves.items() if k not in ADJUSTMENT_ROWS and k != "4090")
        out["4000"][key] = start_k
        for code, value in moves.items():
            out[code][key] = value
        out["4095"][key] = adjusted
        out["4295"][key] = end_k - adjusted
        out["4300"][key] = end_k
    for code in out:
        out[code]["total"] = sum(out[code].values())
    return out


def execute(filters=None):
    f = frappe._dict(filters or {})
    m = matrix(f.organization, f.date_from, f.date_to)
    data = [c.line(code, title, m[code]["total"], "Ф4") for code, title in ROWS]
    data += [{"row": code, "title": title, **m[code]} for code, title in ROWS]
    return c.COLUMNS, data


def run_controls(filters):
    f = frappe._dict(filters or {})
    m = matrix(f.organization, f.date_from, f.date_to)
    total = c.thousands(-c.balance(f.organization, ["40", "41", "42", "43", "44", "45", "46"], f.date_to))
    return [c.check("Ф4-1", "Залишок на кінець (4300) = власний капітал балансу (рядок 1495 Ф1)",
                    abs(m["4300"]["total"] - total) <= 1, f"Ф4: {m['4300']['total']}, баланс: {total} тис. грн",
                    warning=True)]
