# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Factories for retail test data (Fiscal Device Setting, POS Register)."""

import frappe
from hivefirm.tests.factories import make, make_tag


def make_fiscal_device_setting(**values):
    """Create a Fiscal Device Setting with unique title and fiscal number."""
    while True:
        fiscal_number = "1" + make_tag(8, "0123456789")
        if not frappe.db.exists("Fiscal Device Setting", {"fiscal_number": fiscal_number}):
            break
    data = {
        "doctype": "Fiscal Device Setting",
        "title": f"ФП {make_tag()}",
        "organization": values.get("organization") or make("Organization").name,
        "provider": "emulator",
        "fiscal_number": fiscal_number,
    }
    data.update(values)
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc


def make_pos_register(**values):
    """Create a POS Register: an automated retail store that is also its warehouse, an own fiscal device, UAH."""
    from hivefirm.tests.factories.company import make_currency

    organization = values.get("organization") or make("Organization").name
    store = values.get("store") or make("Business Unit", unit_type="retail_store", retail_point_kind="automated").name
    customer = values.get("retail_customer") or make("Counterparty").name
    data = {
        "doctype": "POS Register",
        "title": f"Каса РРО {make_tag()}",
        "organization": organization,
        "store": store,
        "warehouse": values.get("warehouse") or store,
        "fiscal_device": values.get("fiscal_device")
        or make_fiscal_device_setting(organization=organization).name,
        "cash_box": values.get("cash_box") or make("Cash Box", organization=organization).name,
        "currency": values.get("currency") or make_currency("UAH").name,
        "price_type": values.get("price_type") or frappe.db.get_value("Business Unit", store, "retail_price_type")
        or make("Price Type").name,
        "retail_customer": customer,
        "retail_contract": values.get("retail_contract")
        or make("Counterparty Contract", counterparty=customer, organization=organization).name,
        "business_line": values.get("business_line") or make("Business Line").name,
    }
    data.update(values)
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc
