# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Factories for the tests of the month closing and the period closing: a sale of June 2026 from a stock bought for 40 a piece."""

from datetime import date, datetime, timedelta

import frappe
from frappe.beeone.registers.posting import Moment

MONTH = "2026-06-01"


def put_june_receipt(organization, warehouse, item, qty=10, amount=400):
    """The stock receipt of 1 June 2026 (cost 40 a piece): the cost register and the physical stock of the warehouse."""
    from beeone_app.tests.factories.inventory import put_record

    moment = Moment(date(2026, 6, 1), timedelta(0), datetime(2026, 6, 1), "AAA")
    dims = {"organization": organization, "warehouse": warehouse, "item": item, "qty": qty}
    put_record("Stock In Warehouses", "receipt", moment=moment, bin="", **dims)
    return put_record("Stock", "receipt", moment=moment, amount=amount, **dims)


def ensure_closing_data():
    """The predefined data the closing writes with: management accounts, business lines, items (idempotent; a fresh site has
    only part of them because its patches are marked as done without running)."""
    from beeone_app.finance.data.management_accounts import ensure_management_accounts
    from beeone_app.finance.patches import create_predefined_business_lines, create_predefined_items

    ensure_management_accounts()
    create_predefined_business_lines.execute()
    create_predefined_items.execute()


def _enable_accounting(organization):
    """The settings the shipment needs, written straight to the single record (a fresh site has no complete settings)."""
    from beeone_app.company.settings import clear_settings_cache
    from beeone_app.tests.factories.company import make_currency

    settings = frappe.get_doc("BeeOne Settings")
    values = {"use_fixed_assets": 1, "accounting_start_date": settings.accounting_start_date or "2026-01-01"}
    values["accounting_currency"] = settings.accounting_currency or make_currency("UAH").name
    values["default_organization"] = settings.default_organization or organization
    for field, value in values.items():
        frappe.db.set_single_value("BeeOne Settings", field, value)
    clear_settings_cache()


def make_june_sale(ledger=False, late_receipt=False):
    """A posted shipment of one piece for 100 on 15 June 2026 from a stock of 10 pieces for 400; returns the shipment.

    With `late_receipt` 10 more pieces for 800 are received on 20 June, after the sale: the average cost of the month is 60,
    so the closing corrects the cost of the shipment by 20. With `ledger` the organization keeps the regulated ledger since June 2026 (no earlier month to close first).
    """
    from beeone_app.tests.factories.company import make_accounting_policy, make_business_unit, make_organization
    from beeone_app.tests.factories.ledger import make_ledger_policy
    from beeone_app.tests.factories.products import make_item, make_vat_rate
    from beeone_app.tests.factories.sales import make_sales_shipment

    ensure_closing_data()
    organization = make_organization().name
    _enable_accounting(organization)
    make_accounting_policy(organization=organization)
    if ledger:
        make_ledger_policy(organization=organization, period=MONTH)
    warehouse = make_business_unit(unit_type="warehouse").name
    no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or make_vat_rate(vat_kind="not_object", rate=0).name
    item = make_item(vat_rate=no_vat)
    put_june_receipt(organization, warehouse, item.name)
    row = {
        "item": item.name, "stock_owner": "own", "qty": 1, "uom_doctype": "UOM", "uom": item.stock_uom,
        "conversion_factor": 1, "price": 100, "amount": 100, "vat_rate": no_vat, "vat_amount": 0, "total": 100,
    }
    shipment = make_sales_shipment(rows=[row], organization=organization, warehouse=warehouse, submit=True)
    if late_receipt:
        from beeone_app.tests.factories.inventory import put_record

        put_record(
            "Stock", "receipt", moment=Moment(date(2026, 6, 20), timedelta(0), datetime(2026, 6, 20), "AAB"),
            organization=organization, warehouse=warehouse, item=item.name, qty=10, amount=800,
        )
    return shipment


def make_month_closing_doc(organization, **values):
    """A draft Month Closing of June 2026; it does not pass to the ledger unless the test asks (`transfer_to_ledger=1`)."""
    values.setdefault("transfer_to_ledger", 0)
    return frappe.get_doc(
        {"doctype": "Month Closing", "organization": organization, "period_month": MONTH, **values}
    ).insert(ignore_permissions=True)
