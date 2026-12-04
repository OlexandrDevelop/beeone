# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Test data factories for the products module."""

import frappe

from beeone_app.tests.factories import make_tag


def make_uom(**values):
    """Create a UOM with unique default name and symbol."""
    tag = make_tag()
    defaults = {
        "doctype": "UOM",
        "uom_name": f"Test unit {tag}",
        "symbol": f"u{tag}",
        "is_integer": 0,
        "deletion_mark": 0,
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_vat_rate(**values):
    """Create a VAT rate using documented fields; server assigns the code."""
    defaults = {"doctype": "VAT Rate", "vat_name": "VAT " + make_tag(6), "vat_kind": "taxable", "rate": 20.0, "disabled": 0}
    defaults.update(values)
    if "rate" not in values:
        # The rate value is unique, so the default rate is shared between calls.
        existing = frappe.db.get_value("VAT Rate", {"rate": defaults["rate"]}, "name")
        if existing:
            return frappe.get_doc("VAT Rate", existing)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_item_category(**values):
    """Create an Item Category using documented fields; server assigns category_code."""
    defaults = {
        "doctype": "Item Category",
        "category_name": "Категорія " + make_tag(),
        "use_variants": 0,
        "disabled": 0,
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc



def make_item(**values):
    """Create a stock Item with its own UOM and VAT rate; server assigns item_code."""
    defaults = {
        "doctype": "Item",
        "item_name": "Товар " + make_tag(),
        "item_type": "stock",
    }
    if "stock_uom" not in values:
        defaults["stock_uom"] = make_uom().name
    if "vat_rate" not in values:
        defaults["vat_rate"] = make_vat_rate().name
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_item_uom(**values):
    """Create an Item UOM with its own item and UOM; server assigns uom_code."""
    defaults = {"doctype": "Item UOM", "conversion_factor": 12}
    if "item" not in values:
        defaults["item"] = make_item().name
    if "uom" not in values:
        defaults["uom"] = make_uom().name
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_item_variant(**values):
    """Create an Item Variant; owner defaults to a new item that keeps variants."""
    defaults = {"doctype": "Item Variant", "variant_name": "Варіант " + make_tag()}
    if "item" not in values and "item_category" not in values:
        defaults["item"] = make_item(use_variants=1).name
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_item_batch(**values):
    """Create an Item Batch; owner defaults to a new item that keeps batches."""
    defaults = {"doctype": "Item Batch", "batch_no": "Партія " + make_tag()}
    if "item" not in values:
        defaults["item"] = make_item(use_batches=1).name
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_serial_number(**values):
    """Create a serial identity for an item with serial accounting enabled."""
    defaults = {"doctype": "Serial Number", "serial_number": "SN-" + make_tag()}
    if "item" not in values:
        defaults["item"] = make_item(use_serial_numbers=1).name
    defaults.update(values)
    return frappe.get_doc(defaults).insert(ignore_permissions=True)


def make_item_barcode(**values):
    """Create an Item Barcode with a unique code; defaults to a new stock item."""
    defaults = {"doctype": "Item Barcode", "barcode": "T" + make_tag()}
    if "item" not in values:
        item = make_item(item_type="stock")
        defaults["item"] = item.name
        defaults.setdefault("uom", item.stock_uom)
    defaults.update(values)
    return frappe.get_doc(defaults).insert(ignore_permissions=True)


def make_customs_code(**values):
    """Create a Customs Code; a unique 10-digit item code unless the values say otherwise."""
    import random

    defaults = {"doctype": "Customs Code", "customs_name": "УКТЗЕД " + make_tag(), "is_group": 0, "disabled": 0}
    defaults.update(values)
    if not defaults.get("customs_code"):
        length = 10
        while True:
            code = "".join(random.choice("0123456789") for _ in range(length))
            if not frappe.db.exists("Customs Code", {"customs_code": code}):
                break
        defaults["customs_code"] = code
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_item_bundle(**values):
    """Create an Item Bundle for a new bundle item with one component of a new stock item."""
    defaults = {"doctype": "Item Bundle"}
    if "bundle_item" not in values:
        defaults["bundle_item"] = make_item(item_type="bundle").name
    if "components" not in values:
        component = make_item()
        defaults["components"] = [
            {"component": component.name, "qty": 2, "uom": component.stock_uom, "conversion_factor": 1}
        ]
    defaults.update(values)
    return frappe.get_doc(defaults).insert(ignore_permissions=True)


# T-2506: bundle fixtures opt into the documented functional option, as asset fixtures do.
_make_item_without_bundle_option = make_item


def make_item(**values):
    if values.get("item_type") == "bundle":
        from beeone_app.tests.factories.company import make_currency

        settings = frappe.get_doc("BeeOne Settings")
        if not settings.use_bundles:
            if not settings.accounting_currency:
                settings.accounting_currency = make_currency().name
            if not settings.accounting_start_date:
                settings.accounting_start_date = "2026-01-01"
            settings.use_bundles = 1
            settings.save(ignore_permissions=True)
    return _make_item_without_bundle_option(**values)
