# Copyright (c) 2026, HiveFirm contributors
"""Generator for the quarterly tax-benefits report (J0201406)."""

import frappe
from frappe import _

from beeone_app.tax_reporting.forms import common as c


def execute(filters=None):
    filters = frappe._dict(filters or {})
    if not filters.get("organization"):
        return c.COLUMNS, []
    rows = frappe.db.sql(
        """select s.item, i.item_name, i.vat_benefit_code, sum(s.amount) as base
           from `tabSales Register` s join `tabItem` i on i.name = s.item
           join `tabVAT Rate` v on v.name = (select vat_rate from `tabItem` where name = s.item)
          where s.organization = %s and s.posting_date between %s and %s and s.direction = 'receipt'
            and v.vat_kind = 'exempt' and i.vat_benefit_code is not null and i.vat_benefit_code != ''
          group by s.item, i.item_name, i.vat_benefit_code""",
        (filters.organization, filters.date_from, filters.date_to), as_dict=True)
    return c.COLUMNS, [{"benefit_code": r.vat_benefit_code, "item_name": r.item_name or r.item,
                        "base": float(r.base or 0), "benefit": round(float(r.base or 0) * 0.20, 2),
                        "value": round(float(r.base or 0) * 0.20, 2)} for r in rows]


def run_controls(filters):
    filters = frappe._dict(filters or {})
    if not filters.get("organization"):
        return []
    rows = frappe.db.sql(
        """select distinct i.item_name, i.vat_benefit_code
           from `tabSales Register` s join `tabItem` i on i.name = s.item
           join `tabVAT Rate` v on v.name = (select vat_rate from `tabItem` where name = s.item)
          where s.organization = %s and s.posting_date between %s and %s and s.direction = 'receipt'
            and v.vat_kind = 'exempt'""",
        (filters.organization, filters.date_from, filters.date_to), as_dict=True)
    return [c.check(f"ПП-{n}", "Код пільги ПДВ", False,
                    _("Товар «{0}»: не вказано код пільги").format(row.item_name), warning=True)
            for n, row in enumerate(rows, 1) if not row.vat_benefit_code]
