import json
from calendar import monthrange

import frappe
from frappe.utils import flt, getdate

from beeone_app.company.tax_parameters import tax_parameter
from beeone_app.tax_reporting.forms import common as c


def months_in_year(obj, year):
    start = getdate(obj.valid_from)
    end = getdate(obj.valid_to) if obj.valid_to else getdate(f"{year}-12-31")
    first = max(start, getdate(f"{year}-01-01"))
    last = min(end, getdate(f"{year}-12-31"))
    if first > last:
        return 0
    # The right is counted in the month it starts and not in the month it ends.
    first_month = first.month
    last_month = last.month - (1 if last != getdate(f"{year}-{last.month:02d}-{monthrange(year, last.month)[1]}") else 0)
    return max(0, last_month - first_month + 1)


def amount(obj, year):
    months = months_in_year(obj, year)
    if obj.object_kind == "land":
        base = obj.rent_year if obj.land_right == "rent" else flt(obj.normative_value) * flt(obj.rate_percent) / 100
    elif obj.object_kind == "real_estate":
        wage = tax_parameter("min_wage", obj.organization, getdate(f"{year}-01-01")) or 0
        base = flt(obj.area_m2) * flt(wage) * flt(obj.rate_min_wage_percent) / 100
    elif obj.object_kind == "vehicle":
        base = 25000 if year - int(obj.made_year or 0) <= 5 else 0
    else:
        base = 0
    return flt(base * months / 12, 2)


def objects(filters, kind):
    return frappe.get_all("Local Tax Object", filters={"organization": filters.organization, "object_kind": kind},
                          fields="*", order_by="name")


def execute(filters=None):
    filters = frappe._dict(filters or {})
    kind = filters.get("object_kind")
    rows = []
    for index, obj in enumerate(objects(filters, kind), 1):
        value = amount(obj, int(filters.get("year") or getdate(filters.get("date_to") or frappe.utils.today()).year))
        if kind == "vehicle" and not value:
            continue
        rows.append(c.line(index, obj.title, value))
    rows.append(c.line("Разом", "Разом", flt(sum(r["value"] for r in rows), 2)))
    return c.COLUMNS, rows


def appendix_rows(filters, kind):
    year = int(filters.get("year") or getdate(filters.get("date_to") or frappe.utils.today()).year)
    out = []
    for index, obj in enumerate(objects(filters, kind), 1):
        out.append({"code": "ОБ", "line_no": index, "data": json.dumps({"title": obj.title, "months": months_in_year(obj, year), "area_ha": obj.area_ha, "area_m2": obj.area_m2, "normative_value": obj.normative_value, "rate_percent": obj.rate_percent, "amount": amount(obj, year)}, ensure_ascii=False)})
    return out
