# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The share of the use of goods / services in the taxable operations (ПКУ ст. 199, T-3040).

- 199.1: goods / services used both in the taxable and in the exempt / outside-scope operations give the credit only in the share
  of the taxable operations; the rest is the compensating liability (line 4.x of the declaration);
- 199.2: the share is the taxable operations in the total volume of the supplies of the PREVIOUS calendar year, calculated
  in the December declaration (Д5, table 1, row 1) and used during the next year;
- 199.3: when the payer has no supplies of the previous year, the share is that of the first reporting period in which
  such operations are declared (Д5, table 1, row 2);
- 199.4: after the year the credit taken by the share of 199.2 is recalculated by the actual share of the year; the
  difference of the VAT is the correction of the liabilities (lines 4.1.1, 4.2.1, 4.3.1 of the declaration, Д5 table 2).

The volumes are the posted sales documents' rows (the sales shipments, the service acts, the retail sales reports) in
hryvnias without VAT by the VAT kind of the row: taxable (the standard and the zero rates), exempt, not an object.
Cancelled documents (docstatus 2) are not counted, so a cancelled sale leaves the volume (and the share) as it was."""

import frappe
from frappe.utils import flt, getdate

from datetime import date

# (document, row table, parentfield, the document has the currency rate)
SUPPLY_SOURCES = (("Sales Shipment", "Sales Shipment Inventory", "inventory", True),
                  ("Service Act", "Service Act Service", "services", True),
                  ("Retail Sales Report Doc", "Retail Sales Report Item", "inventory", False))
KINDS = ("taxable", "exempt", "not_object")
PRECISION = 2


def supplies(organization, date_from, date_to, kinds=KINDS):
    """{vat kind: volume in UAH without VAT} of the posted documents of [date_from, date_to]."""
    out = dict.fromkeys(KINDS, 0.0)
    if not organization:
        return out
    for doctype, child, table, currency in SUPPLY_SOURCES:
        rate = ("ifnull(nullif(d.exchange_rate, 0), 1) / ifnull(nullif(d.exchange_multiplicity, 0), 1)"
                if currency else "1")
        rows = frappe.db.sql(
            f"""select r.vat_kind, sum((c.total - ifnull(c.vat_amount, 0)) * {rate}) from `tab{child}` c
                join `tab{doctype}` d on d.name = c.parent
                join `tabVAT Rate` r on r.name = c.vat_rate
                where d.docstatus = 1 and d.organization = %s and c.parentfield = %s
                  and d.posting_date between %s and %s and r.vat_kind in %s group by r.vat_kind""",
            (organization, table, date_from, date_to, tuple(kinds)),
        )
        for kind, value in rows:
            out[kind] += flt(value)
    return {kind: flt(value, PRECISION) for kind, value in out.items()}


def share_of(volumes):
    """The share (percent, two digits) of the taxable operations in the total volume; None when there is no volume."""
    total = sum(volumes.values())
    if total <= 0:
        return None
    return flt(volumes["taxable"] * 100 / total, PRECISION)


def year_volumes(organization, year):
    return supplies(organization, date(year, 1, 1), date(year, 12, 31))


def first_period(organization, year, until=None):
    """(month, volumes) of the first month of `year` (up to the month of `until`) with supplies; None when there are none."""
    last = getdate(until).month if until and getdate(until).year == year else 12
    for month in range(1, last + 1):
        end = date(year + (month == 12), month % 12 + 1, 1)
        volumes = supplies(organization, date(year, month, 1), date.fromordinal(end.toordinal() - 1))
        if sum(volumes.values()) > 0:
            return month, volumes
    return None


def credit_share(organization, on):
    """(share, article) of the credit for the purchases of the date `on`: 199.2 by the previous year, else 199.3 by the first
    period of the year; (None, None) when the organization has no supplies to calculate it."""
    year = getdate(on).year
    share = share_of(year_volumes(organization, year - 1))
    if share is not None:
        return share, "199.2"
    first = first_period(organization, year, on)
    if first:
        return share_of(first[1]), "199.3"
    return None, None


def annual_recalculation(organization, year):
    """199.4: the rows of Д5 table 2 and the sums by the rate of the VAT Credit lines with the credit «pro_rata» of the year.

    `share` is the actual share of the year; a row's `delta` is the VAT by which the liabilities change:
    the credit taken − the credit by the actual share (a positive one increases the liabilities). `base` is the part of the
    row's base that this VAT belongs to. Returns {"volumes", "share", "rows", "totals": {percent: {"base", "vat"}}}."""
    volumes = year_volumes(organization, year)
    share = share_of(volumes)
    result = {"volumes": volumes, "share": share, "rows": [], "totals": {}, "credits": 0}
    if share is None:
        return result
    credit = frappe.get_all(
        "VAT Credit",
        filters={"organization": organization, "credit_kind": "pro_rata", "erpn_reg_number": ["!=", ""],
                 "tax_period": ["between", [date(year, 1, 1), date(year, 12, 31)]]},
        fields=["name", "tax_document", "supplier_invoice_date", "erpn_reg_number", "vat_rate", "base", "credit_vat",
                "non_credit_vat"],
        order_by="supplier_invoice_date, name",
        limit_page_length=0,
    )
    result["credits"] = len(credit)
    rates = {}
    for row in credit:
        vat = flt(row.credit_vat) + flt(row.non_credit_vat)
        if not vat:
            continue
        if row.vat_rate not in rates:
            rates[row.vat_rate] = int(flt(frappe.db.get_value("VAT Rate", row.vat_rate, "rate")))
        percent = rates[row.vat_rate]
        delta = flt(flt(row.credit_vat) - flt(vat * share / 100, 2), 2)
        if not delta:
            continue
        base = flt(flt(row.base) * delta / vat, 2)
        result["rows"].append({"date": row.supplier_invoice_date, "number": row.erpn_reg_number, "percent": percent,
                               "base": base, "vat": delta, "source": row.tax_document})
        total = result["totals"].setdefault(percent, {"base": 0.0, "vat": 0.0})
        total["base"] = flt(total["base"] + base, 2)
        total["vat"] = flt(total["vat"] + delta, 2)
    return result
