# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Ф4 «Звіт про власний капітал» (НП(С)БО 1, 1С: РегламентированныйОтчетОСобственномКапитале).

The columns are the equity accounts (40 зареєстрований, 41 дооцінки, 42 додатковий, 43 резервний, 44 нерозподілений
прибуток, 46 неоплачений, 45 вилучений — the last two with a minus); the rows are the balance at the start and the end
of the year and the changes found by the corresponding accounts; what the named rows do not explain is «Інші зміни»
(4290), so the end always agrees with the start and the changes. The table of the form is the appendix «Ф4»; the lines
give the column «Разом». Thousands of hryvnias.
"""

import frappe
from frappe.utils import add_days, getdate

from beeone_app.tax_reporting.forms import common as c

COLUMNS_EQ = [("registered", "40", "Зареєстрований капітал"), ("revaluation", "41", "Капітал у дооцінках"),
              ("additional", "42", "Додатковий капітал"), ("reserve", "43", "Резервний капітал"),
              ("retained", "44", "Нерозподілений прибуток"), ("unpaid", "46", "Неоплачений капітал"),
              ("withdrawn", "45", "Вилучений капітал")]
CASH_AND_OTHER = None  # any corresponding account
ROWS = [("4000", "Залишок на початок року"), ("4100", "Чистий прибуток (збиток) за звітний період"),
        ("4111", "Дооцінка (уцінка) необоротних активів"), ("4200", "Виплати власникам (дивіденди)"),
        ("4205", "Спрямування прибутку до зареєстрованого капіталу"), ("4210", "Відрахування до резервного капіталу"),
        ("4240", "Внески учасників: внески до капіталу"), ("4245", "Погашення заборгованості з капіталу"),
        ("4260", "Вилучення капіталу: викуп частки"), ("4290", "Інші зміни в капіталі"),
        ("4295", "Разом змін у капіталі"), ("4300", "Залишок на кінець року")]


def _credit_net(org, d1, d2, account, corr):
    """The increase of the equity account by the corresponding one: Кт account Дт corr − Дт account Кт corr."""
    return c.turnover(org, d1, d2, dr=corr, cr=[account]) - c.turnover(org, d1, d2, dr=[account], cr=corr)


def matrix(organization, date_from, date_to) -> dict:
    """{row: {column key: thousands}}."""
    d1, d2 = getdate(date_from), getdate(date_to)
    before = add_days(d1, -1)
    out = {code: {} for code, _t in ROWS}
    for key, account, _title in COLUMNS_EQ:
        start = -c.balance(organization, [account], before)
        end = -c.balance(organization, [account], d2)
        moves = {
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
        moves["4290"] = end_k - start_k - sum(moves.values())
        out["4000"][key] = start_k
        for code, value in moves.items():
            out[code][key] = value
        out["4295"][key] = end_k - start_k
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
