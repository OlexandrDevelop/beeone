"""Generators for the six 2026 State Statistics forms in T-2574.

The row values are deliberately kept in the report rows: this makes the ICT form
manual and preserves manual corrections when a report is filled again.
"""
from decimal import Decimal, ROUND_HALF_UP

import frappe
from frappe.utils import flt, getdate

from beeone_app.tax_reporting.forms import common as c


def _k1(value):
    return float((Decimal(str(value or 0)) / 1000).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def _period(filters):
    f = frappe._dict(filters or {})
    return f.organization, getdate(f.date_from), getdate(f.date_to)


def _ledger(org, d1, d2, dr=None, cr=None):
    return c.turnover(org, d1, d2, dr=dr, cr=cr)


def wage_debt_values(org, d1, d2):
    # 661 credit balance includes the current month's accrual; subtract it to
    # leave only overdue wages as required by the approved form.
    balance = -c.balance(org, ("661",), d2)
    current = flt(frappe.db.sql(
        """select coalesce(sum(i.amount), 0) from `tabPayroll Accrual Item` i
           join `tabPayroll Accrual` a on a.name = i.parent
          where a.docstatus = 1 and a.organization = %s and a.pay_period between %s and %s""",
        (org, d1, d2))[0][0])
    debt = max(balance - current, 0)
    people = frappe.db.sql(
        """select count(distinct i.employee) from `tabPayroll Accrual Item` i
           join `tabPayroll Accrual` a on a.name = i.parent
          where a.docstatus = 1 and a.organization = %s and a.pay_period < %s
            and a.pay_period >= %s and i.amount > 0""",
        (org, d1, "1900-01-01"))[0][0]
    return {"debt": _k1(debt), "employees": int(people or 0), "accrual": _k1(current)}


def investments_values(org, d1, d2):
    # 15↔15 is an internal transfer and is excluded from capital investment.
    rows = {}
    for key, prefixes in (("buildings", ("151",)), ("machines", ("152",)),
                          ("intangibles", ("154", "155"))):
        rows[key] = _k1(_ledger(org, d1, d2, dr=list(prefixes), cr=None) -
                        _ledger(org, d1, d2, dr=list(prefixes), cr=["15"]))
    rows["total"] = round(sum(rows.values()), 1)
    return rows


def _retail_sales(org, d1, d2):
    return flt(frappe.db.sql(
        """select coalesce(sum(s.amount), 0) from `tabSales Register` s
           join `tabBusiness Unit` u on u.name = s.warehouse
          where s.organization = %s and s.posting_date between %s and %s
            and u.unit_type = 'retail_store'""", (org, d1, d2))[0][0])


def _stock(org, on_date, retail=False):
    # Inventory balances are represented by the ledger account 281.  Retail
    # stock is restricted by the retail warehouses when that dimension exists.
    if retail:
        stores = frappe.get_all("Business Unit", filters={"unit_type": "retail_store"}, pluck="name")
        if not stores:
            return 0
        return flt(frappe.db.sql(
            """select coalesce(sum(amount), 0) from `tabLedger Entry`
               where organization = %s and posting_date <= %s and account_dr like '281%%'
                 and (business_unit in %s or account_cr in %s)""", (org, on_date, tuple(stores), tuple(stores)))[0][0])
    return c.balance(org, ("281",), on_date) * -1


def wholesale_values(org, d1, d2):
    net = _ledger(org, d1, d2, cr=["702"]) - _ledger(org, d1, d2, dr=["702"], cr=["64"])
    return {"turnover": _k1(net - _retail_sales(org, d1, d2)), "stock": _k1(_stock(org, d2))}


def retail_values(org, d1, d2):
    return {"sales": _k1(_retail_sales(org, d1, d2)), "stock": _k1(_stock(org, d2, retail=True))}


def services_trade_values(org, d1, d2):
    rows = frappe.db.sql(
        """select k.country, coalesce(sum(s.amount), 0) amount from `tabSales Register` s
           join `tabCounterparty` k on k.name = s.counterparty
           join `tabItem` i on i.name = s.item
          where s.organization = %s and s.posting_date between %s and %s
            and k.is_nonresident = 1 and i.item_type in ('service', 'work') group by k.country""",
        (org, d1, d2), as_dict=True)
    return {r.country or "": _k1(r.amount) for r in rows}


def execute(kind, filters=None):
    org, d1, d2 = _period(filters)
    if kind == "stat_wage_debt":
        values = wage_debt_values(org, d1, d2)
        return c.COLUMNS, [c.line("debt", "Заборгованість із заробітної плати, тис. грн", values["debt"]),
                           c.line("employees", "Кількість працівників, яким не виплачено", values["employees"]),
                           c.line("accrual", "Нараховано за місяць, тис. грн", values["accrual"])]
    if kind == "stat_investments":
        values = investments_values(org, d1, d2)
        return c.COLUMNS, [c.line(k, title, values[k]) for k, title in
                           (("total", "Капітальні інвестиції, тис. грн"), ("buildings", "Будівлі, тис. грн"),
                            ("machines", "Машини й обладнання, тис. грн"), ("intangibles", "Нематеріальні активи, тис. грн"))]
    if kind == "stat_wholesale":
        values = wholesale_values(org, d1, d2)
        return c.COLUMNS, [c.line("turnover", "Оптовий товарооборот без ПДВ, тис. грн", values["turnover"]),
                           c.line("stock", "Запаси товарів на кінець кварталу, тис. грн", values["stock"])]
    if kind == "stat_retail_stock":
        values = retail_values(org, d1, d2)
        return c.COLUMNS, [c.line("sales", "Роздрібний продаж, тис. грн", values["sales"]),
                           c.line("stock", "Запаси на роздрібних складах, тис. грн", values["stock"])]
    if kind == "stat_services_trade":
        return c.COLUMNS, [c.line(country or "country", f"Послуги нерезидентам: {country or 'країна'}", value)
                           for country, value in services_trade_values(org, d1, d2).items()]
    if kind == "stat_ict":
        return c.COLUMNS, []
    raise KeyError(kind)


def controls(kind, filters=None):
    if kind != "stat_wage_debt":
        return []
    org, d1, d2 = _period(filters)
    debt = wage_debt_values(org, d1, d2)["debt"]
    return [c.check("debt", "Є заборгованість із заробітної плати", debt > 0,
                    "Заборгованості немає — 3-борг не подається", warning=True)]
