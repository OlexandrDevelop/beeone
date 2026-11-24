# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""1-послуги «Обсяг реалізованих послуг» (квартальна, Держстат; 1С: РегламентированныйОтчетОбОбъемахРеализованныхУслуг).

The services sold in the quarter without VAT: the revenue of the services (Кт 703 − Дт 703 without the closing, as line
2000 of Ф2 counts it) — in all and to the population (the counterparties — individuals); thousands of hryvnias with one
decimal.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import flt, getdate

from hivefirm.tax_reporting.forms import common as c


def _k1(value):
    return float((Decimal(str(value or 0)) / 1000).quantize(Decimal("0.1"), ROUND_HALF_UP))


def values(organization, date_from, date_to):
    d1, d2 = getdate(date_from), getdate(date_to)
    revenue = c.turnover(organization, d1, d2, cr=["703"]) - c.turnover(organization, d1, d2, dr=["703"], cr=["79", "703"]) \
        - c.turnover(organization, d1, d2, dr=["703"], cr=["64"])
    services = frappe.get_all("Item", filters={"item_type": ["in", ["service", "work"]]}, pluck="name")
    population = 0
    if services and frappe.get_meta("Counterparty").has_field("counterparty_kind"):
        population = flt(frappe.db.sql(
            """select coalesce(sum(s.amount), 0) from `tabSales Register` s join `tabCounterparty` k on k.name = s.counterparty
               where s.organization = %s and s.posting_date between %s and %s and s.item in %s
                 and k.counterparty_kind = 'individual'""", (organization, d1, d2, tuple(services)))[0][0])
    return {"1": _k1(revenue), "2": _k1(population)}


def execute(filters=None):
    f = frappe._dict(filters or {})
    v = values(f.organization, f.date_from, f.date_to)
    return c.COLUMNS, [c.line("1", "Обсяг реалізованих послуг (без ПДВ), тис. грн", v["1"]),
                       c.line("2", "у т. ч. населенню, тис. грн", v["2"])]
