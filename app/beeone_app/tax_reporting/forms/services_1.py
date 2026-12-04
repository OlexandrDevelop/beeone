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

from beeone_app.tax_reporting.forms import common as c


def _k1(value):
    return float((Decimal(str(value or 0)) / 1000).quantize(Decimal("0.1"), ROUND_HALF_UP))


MONTHS = ("січень", "лютий", "березень", "квітень", "травень", "червень", "липень", "серпень", "вересень", "жовтень",
          "листопад", "грудень")


def _net(organization, d1, d2):
    """The revenue of the services without VAT (Кт 703 − Дт 703 without the closing and the VAT) and its VAT."""
    vat = c.turnover(organization, d1, d2, dr=["703"], cr=["64"])
    revenue = c.turnover(organization, d1, d2, cr=["703"]) - c.turnover(organization, d1, d2, dr=["703"], cr=["79", "703"]) - vat
    return revenue, vat


def values(organization, date_from, date_to):
    """The lines of the form (наказ Держстату № 192 від 13.06.2019): 01 гр. 1 — all the consumers with VAT, 01 гр. 2 —
    without VAT, 02 гр. 1 — the population with VAT (≤ 01 гр. 1), the months of the quarter without VAT (гр. 2)."""
    from frappe.utils import add_months, get_first_day, get_last_day

    d1, d2 = getdate(date_from), getdate(date_to)
    revenue, vat = _net(organization, d1, d2)
    services = frappe.get_all("Item", filters={"item_type": ["in", ["service", "work"]]}, pluck="name")
    population = 0
    if services and frappe.get_meta("Counterparty").has_field("counterparty_kind"):
        population = flt(frappe.db.sql(
            """select coalesce(sum(s.amount + coalesce(s.vat_amount, 0)), 0) from `tabSales Register` s
               join `tabCounterparty` k on k.name = s.counterparty
               where s.organization = %s and s.posting_date between %s and %s and s.item in %s
                 and k.counterparty_kind = 'individual'""", (organization, d1, d2, tuple(services)))[0][0])
    out = {"01.1": _k1(revenue + vat), "01.2": _k1(revenue), "02.1": _k1(min(population, revenue + vat))}
    month = get_first_day(d1)
    while month <= d2:
        out[f"M{month.month}"] = _k1(_net(organization, month, min(get_last_day(month), d2))[0])
        month = add_months(month, 1)
    return out


def execute(filters=None):
    f = frappe._dict(filters or {})
    v = values(f.organization, f.date_from, f.date_to)
    data = [c.line("01.1", "Обсяг реалізованих послуг усім споживачам (включаючи ПДВ), тис. грн", v["01.1"]),
            c.line("01.2", "Обсяг реалізованих послуг усім споживачам (без ПДВ), тис. грн", v["01.2"]),
            c.line("02.1", "у тому числі населенню (включаючи ПДВ), тис. грн", v["02.1"])]
    data += [c.line(code, f"{MONTHS[int(code[1:]) - 1]} (без ПДВ), тис. грн", value)
             for code, value in v.items() if code.startswith("M")]
    return c.COLUMNS, data
