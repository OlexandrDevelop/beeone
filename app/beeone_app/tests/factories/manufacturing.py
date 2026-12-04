# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Factories for manufacturing test data."""

import string

from beeone_app.tests.factories import make_tag

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None


def make_operation(**values):
    """Create an Operation with unique default code and title."""
    tag = make_tag(6, alphabet=string.ascii_lowercase + string.digits)
    title = values.pop("title", f"Operation {tag}")
    norm_hours = values.pop("norm_hours", None)
    if norm_hours is None:
        std_min = values.pop("standard_time_minutes", None)
        norm_hours = float(std_min) / 60.0 if std_min is not None else 1.0
    rate = values.pop("rate", values.pop("standard_rate", 100.0))
    description = values.pop("description", values.pop("comment", None))

    defaults = {
        "doctype": "Operation",
        "code": f"OP{tag[:5]}",
        "name": title,
        "title": title,
        "item": None,
        "norm_hours": norm_hours,
        "rate": rate,
        "resource_kind": None,
        "work_kind": None,
        "description": description,
        "deletion_mark": 0,
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from beeone_app.manufacturing.doctype.operation.operation import Operation
    return Operation(defaults)


def make_bill_of_materials(**values):
    """Create a Bill of Materials with a unique title, a stock product and one material row."""
    from beeone_app.tests.factories.products import make_item

    tag = make_tag(6, alphabet=string.ascii_lowercase + string.digits)
    item = values.pop("item", None) or make_item().name
    materials = values.pop("materials", None)
    if materials is None:
        materials = [{"item": make_item().name, "qty": 1}]
    defaults = {
        "doctype": "Bill of Materials",
        "title": f"Специфікація {tag}",
        "item": item,
        "qty": 1,
        "materials": materials,
    }
    defaults.update(values)
    return frappe.get_doc(defaults).insert(ignore_permissions=True)


def make_production_order(**values):
    """Create a valid Production Order: organization, department, two warehouses, a business line and one
    `products` row (a stock item with its own Bill of Materials, qty 1)."""
    from beeone_app.tests.factories.company import make_business_unit, make_organization
    from beeone_app.tests.factories.finance import make_business_line
    from beeone_app.tests.factories.products import make_item

    rows = values.pop("products", None)
    if rows is None:
        item = make_item()
        bom = make_bill_of_materials(item=item.name)
        rows = [{"item": item.name, "bom": bom.name, "qty": 1, "uom_doctype": "UOM", "uom": item.stock_uom}]
    defaults = {
        "doctype": "Production Order",
        "posting_date": "2026-06-15",
        "organization": values.get("organization") or make_organization().name,
        "state": "planned",
        "department": values.get("department") or make_business_unit(unit_type="department").name,
        "warehouse_output": values.get("warehouse_output") or make_business_unit(unit_type="warehouse").name,
        "warehouse_materials": values.get("warehouse_materials") or make_business_unit(unit_type="warehouse").name,
        "start_date": "2026-06-15",
        "finish_date": "2026-06-20",
        "business_line": values.get("business_line") or make_business_line().name,
        "products": rows,
    }
    defaults.update(values)
    return frappe.get_doc(defaults).insert(ignore_permissions=True)


def make_work_in_progress_entry(**values):
    """Post one receipt into the register «Work In Progress» by a helper registrar and return the registrar.

    Defaults: new organization, cost element `materials`, amount 100. `movement` ('receipt' or 'expense') is taken
    from `values`; the rest are dimensions (department, production_order, product, product_variant, cost_element)
    and the resource `amount`.
    """
    from beeone_app.tests.factories.company import make_organization
    from beeone_app.tests.factories.inventory import put_record

    movement = values.pop("movement", "receipt")
    row = {"organization": values.get("organization") or make_organization().name, "cost_element": "materials", "amount": 100}
    row.update(values)
    return put_record("Work In Progress", movement, **row)
