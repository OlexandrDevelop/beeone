# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""VAT Payer Data Table (J1312304): KVED and trade codes from sales and purchases."""

import json
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import add_months, getdate

from beeone_app.tax_reporting.forms import common as c


def execute(filters=None):
    filters = frappe._dict(filters or {})
    organization = filters.get("organization")
    date_to = getdate(filters.get("date_to") or frappe.utils.today())

    if not organization:
        return c.COLUMNS, []

    # Main KVED from organization
    kved = frappe.db.get_value("Organization", organization, "main_kved") or ""

    # Date range: 12 months back
    date_from = add_months(date_to, -12)

    # Get all trade codes from sales and purchases
    supply_codes = set()
    purchase_codes = set()

    # Sales Register: get distinct items
    sales_items = frappe.db.sql("""
        select distinct item from `tabSales Register`
        where organization = %s and posting_date between %s and %s and item is not null
    """, (organization, date_from, date_to), as_dict=True)

    for row in sales_items:
        item = row.get("item")
        if item:
            # Get customs_code and service_code from Item
            codes = frappe.db.get_value("Item", item, ["customs_code", "service_code"], as_dict=True) or {}
            if codes.get("customs_code"):
                supply_codes.add(codes.customs_code)
            if codes.get("service_code"):
                supply_codes.add(codes.service_code)

    # Purchase Register: get distinct items (if the table exists)
    if frappe.db.exists("DocType", "Purchase Register"):
        purchase_items = frappe.db.sql("""
            select distinct item from `tabPurchase Register`
            where organization = %s and posting_date between %s and %s and item is not null
        """, (organization, date_from, date_to), as_dict=True)

        for row in purchase_items:
            item = row.get("item")
            if item:
                # Get customs_code and service_code from Item
                codes = frappe.db.get_value("Item", item, ["customs_code", "service_code"], as_dict=True) or {}
                if codes.get("customs_code"):
                    purchase_codes.add(codes.customs_code)
                if codes.get("service_code"):
                    purchase_codes.add(codes.service_code)

    # Build table rows
    rows = []
    if kved:
        supply_list = sorted(list(supply_codes)) if supply_codes else []
        purchase_list = sorted(list(purchase_codes)) if purchase_codes else []

        rows = [c.line(
            "01",
            f"КВЕД {kved}: {', '.join(supply_list[:99])}",
            0,
            section="appendix",
            source=json.dumps({
                "kved": kved,
                "supply": supply_list[:99],
                "use": purchase_list[:99]
            })
        )]

    return c.COLUMNS, rows


def run_controls(filters):
    filters = frappe._dict(filters or {})
    organization = filters.get("organization")

    checks = []

    # Check 1: VAT number exists
    vat_number = frappe.db.get_value("Organization", organization, "vat_number") if organization else None
    checks.append(c.check("ПД-1", "ІПН платника ПДВ", bool(vat_number),
                          "Організація повинна мати ІПН платника ПДВ" if not vat_number else ""))

    if organization:
        date_to = getdate(filters.get("date_to") or frappe.utils.today())
        date_from = add_months(date_to, -12)

        # Get supply and purchase codes from items
        supply_codes = set()
        sales_items = frappe.db.sql("""
            select distinct item from `tabSales Register`
            where organization = %s and posting_date between %s and %s and item is not null
        """, (organization, date_from, date_to), as_dict=True)

        for row in sales_items:
            item = row.get("item")
            if item:
                codes = frappe.db.get_value("Item", item, ["customs_code", "service_code"], as_dict=True) or {}
                if codes.get("customs_code"):
                    supply_codes.add(codes.customs_code)
                if codes.get("service_code"):
                    supply_codes.add(codes.service_code)

        # Check 2: At least one row of data
        checks.append(c.check("ПД-2", "Наявність даних", bool(supply_codes),
                              "Немає даних про товари та послуги, що постачаються" if not supply_codes else "", warning=True))

        # Check 3: Max 99 rows
        total_rows = len(supply_codes)
        checks.append(c.check("ПД-3", "Не більше 99 рядків", total_rows <= 99,
                              f"Не більше 99 рядків (є {total_rows})" if total_rows > 99 else ""))

    return checks
