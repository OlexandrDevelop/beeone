"""Factories for inventory test data."""

import frappe

from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.company import make_business_unit


def make_storage_bin(**values):
    """Create a Storage Bin element; the owner is a new warehouse with bins unless `warehouse` is given."""
    doc_values = {"doctype": "Storage Bin", "title": f"Комірка {make_tag(8)}", "is_group": 0}
    if not values.get("warehouse"):
        doc_values["warehouse"] = make_business_unit(unit_type="warehouse", use_bins=1).name
    doc_values.update(values)
    return frappe.get_doc(doc_values).insert()


REGISTER_FIXTURE = "Register Fixture"
MOVEMENTS = ("receipt", "expense")


def _ensure_register_fixture():
    """Create the helper registrar DocType on the first call (a test submittable DocType, custom=1)."""
    if frappe.db.exists("DocType", REGISTER_FIXTURE):
        return
    frappe.get_doc(
        {
            "doctype": "DocType",
            "name": REGISTER_FIXTURE,
            "module": "Core",
            "custom": 1,
            "is_submittable": 1,
            "fields": [
                {"fieldname": "posting_date", "label": "Posting Date", "fieldtype": "Date"},
                {"fieldname": "posting_time", "label": "Posting Time", "fieldtype": "Time"},
                {"fieldname": "register", "label": "Register", "fieldtype": "Data"},
            ],
            "permissions": [{"role": "System Manager", "read": 1, "write": 1, "create": 1, "submit": 1, "cancel": 1}],
        }
    ).insert(ignore_permissions=True)
    frappe.db.commit()


def put_record(register, movement, moment=None, **values):
    """Post one record into `register` by a new submitted `Register Fixture` registrar and return the registrar.

    `movement` is 'receipt' or 'expense': an expense stores the resources with a minus sign and the direction
    field of the register gets the movement. `moment` is a `frappe.beeone.registers.posting.Moment`; by default now.
    """
    from datetime import timedelta

    from frappe.beeone.registers.posting import Moment
    from frappe.beeone.registers.record_set import RecordSet, register_write
    from frappe.utils import get_datetime, getdate, now_datetime

    if movement not in MOVEMENTS:
        raise ValueError(f"movement must be one of {MOVEMENTS}, got {movement!r}")
    reg = frappe.get_doc("Register", register)
    _ensure_register_fixture()
    now = now_datetime()
    registrar = frappe.get_doc(
        {"doctype": REGISTER_FIXTURE, "register": register, "posting_date": getdate(now), "posting_time": now.time()}
    ).insert(ignore_permissions=True)
    registrar.submit()

    sign = 1 if movement == "receipt" else -1
    row = dict(values)
    for field in reg.fields:
        if field.role == "Resource" and row.get(field.fieldname) is not None:
            row[field.fieldname] = sign * abs(row[field.fieldname])
    if reg.direction_field:
        row[reg.direction_field] = movement
    moment = moment or Moment(getdate(now), timedelta(0), get_datetime(now), registrar.name)
    with register_write():
        RecordSet(register, REGISTER_FIXTURE, registrar.name, moment=moment).append([row])
    return registrar


def put_stock(organization, warehouse, item, qty, amount=0, movement="receipt", **dims):
    """Post a receipt (or an expense) of own stock: dims are item_variant, batch, customer_order, production_order."""
    return put_record(
        "Stock", movement, organization=organization, warehouse=warehouse, item=item, qty=qty, amount=amount, **dims
    )


def balance(register, **dims):
    """Current balance of all resources of `register` over the rows that match `dims`.

    A dimension given as None or '' selects the rows where it is empty; one not given is not filtered.
    Summed from the rows, so it does not depend on the totals of the register.
    """
    reg = frappe.get_doc("Register", register)
    resources = [f.fieldname for f in reg.fields if f.role == "Resource"]
    filters = {}
    for name, value in dims.items():
        filters[name] = ["is", "not set"] if value in (None, "") else value
    rows = frappe.get_all(reg.register_doctype, filters=filters, fields=[*resources], order_by=None, limit=0)
    return {r: float(sum(row.get(r) or 0 for row in rows)) for r in resources}


def make_stock_dims():
    """Ready organization, warehouse and item (names) for a Stock record."""
    from beeone_app.tests.factories.company import make_organization
    from beeone_app.tests.factories.products import make_item

    return {
        "organization": make_organization().name,
        "warehouse": make_business_unit(unit_type="warehouse").name,
        "item": make_item().name,
    }


def put_bin_stock(organization, warehouse, item, qty, bin="", **dims):
    """Post a receipt of the physical stock in a bin (empty `bin` = without a bin) into «Stock In Warehouses»."""
    movement = dims.pop("movement", "receipt")
    return put_record(
        "Stock In Warehouses",
        movement,
        organization=organization,
        warehouse=warehouse,
        item=item,
        qty=qty,
        bin=bin or "",
        **dims,
    )


def put_to_ship(organization, warehouse, basis_document, item, qty, **dims):
    """Post a receipt of the stock placed to ship under `basis_document` into «Stock To Ship»."""
    movement = dims.pop("movement", "receipt")
    dims.setdefault("basis_document_type", "Sales Shipment")
    return put_record(
        "Stock To Ship",
        movement,
        organization=organization,
        warehouse=warehouse,
        basis_document=basis_document,
        item=item,
        qty=qty,
        **dims,
    )


def put_to_receive(organization, warehouse, basis_document, item, qty, **dims):
    """Post a receipt of the stock formalized but not yet received under `basis_document` into «Stock To Receive»."""
    movement = dims.pop("movement", "receipt")
    dims.setdefault("basis_document_type", "Purchase Receipt")
    return put_record(
        "Stock To Receive",
        movement,
        organization=organization,
        warehouse=warehouse,
        basis_document=basis_document,
        item=item,
        qty=qty,
        **dims,
    )


def put_serial(organization, serial_number, state, warehouse="", bin="", qty=1):
    """Post a receipt of a serial number in `state` into «Serial Numbers Stock» (empty `warehouse`/`bin` = none).

    A negative `qty` posts an expense of the same key.
    """
    return put_record(
        "Serial Numbers Stock",
        "receipt" if qty >= 0 else "expense",
        organization=organization,
        serial_number=serial_number,
        state=state,
        warehouse=warehouse or "",
        bin=bin or "",
        qty=abs(qty),
    )


def put_consignment(organization, kind, state, counterparty, contract, item, qty, amount=0, **dims):
    """Post a receipt (or an expense) of the consignment stock into «Consignment Stock».

    `kind` is 'transferred' or 'accepted', `state` is 'on_hand' or 'sold'; dims are item_variant, batch.
    """
    movement = dims.pop("movement", "receipt")
    return put_record(
        "Consignment Stock",
        movement,
        organization=organization,
        kind=kind,
        state=state,
        counterparty=counterparty,
        contract=contract,
        item=item,
        qty=qty,
        amount=amount,
        **dims,
    )


def make_stock_count(**values):
    """Create a valid unsubmitted Stock Count: a new organization, a warehouse and a department (unless given)
    and one `inventory` row (accounting_qty = actual_qty = 1, unit_cost 10, base unit of a new item)."""
    from beeone_app.tests.factories.company import make_organization
    from beeone_app.tests.factories.products import make_item

    item = make_item()
    row = {
        "item": item.name,
        "uom_doctype": "UOM",
        "uom": item.stock_uom,
        "conversion_factor": 1,
        "accounting_qty": 1,
        "actual_qty": 1,
        "deviation_qty": 0,
        "unit_cost": 10,
        "deviation_amount": 0,
    }
    defaults = {
        "doctype": "Stock Count",
        "posting_date": "2026-06-15",
        "organization": values.get("organization") or make_organization().name,
        "warehouse": values.get("warehouse") or make_business_unit(unit_type="warehouse").name,
        "department": values.get("department") or make_business_unit(unit_type="department").name,
        "inventory": [row],
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_warehouse_issue_order(**values):
    """Create a valid draft Warehouse Issue Order: a new organization, an order-scheme warehouse and a posted Sales
    Shipment basis of the same organization and warehouse (unless given), and one `inventory` row (qty 1, base unit
    of a new item; of the shipped item when the basis is made here)."""
    from beeone_app.tests.factories.company import make_organization
    from beeone_app.tests.factories.products import make_item
    from beeone_app.tests.factories.sales import make_sales_shipment

    organization = values.get("organization") or make_organization().name
    # the order is issued from an order-scheme warehouse only (SKL-070 «Склад … не є ордерним»)
    warehouse = values.get("warehouse") or make_business_unit(
        unit_type="warehouse", use_order_scheme=1, order_scheme_from="2026-01-01"
    ).name
    item = make_item()
    defaults = {
        "doctype": "Warehouse Issue Order",
        "posting_date": "2026-06-15",
        "organization": organization,
        "warehouse": warehouse,
        "inventory": [
            {"item": item.name, "qty": 1, "uom_doctype": "UOM", "uom": item.stock_uom, "conversion_factor": 1}
        ],
    }
    defaults.update(values)
    if "basis_document" not in defaults:
        defaults["basis_document_type"] = "Sales Shipment"
        # a posted shipment of an order-scheme warehouse leaves the expected shipment the order closes (SKL-072)
        from datetime import timedelta

        from frappe.beeone.registers.posting import Moment
        from frappe.utils import get_datetime, getdate

        shipment = make_sales_shipment(organization=organization, warehouse=warehouse)
        opening = Moment(getdate("2026-01-01"), timedelta(0), get_datetime("2026-01-01"), "")
        for row in shipment.inventory:
            put_stock(organization, warehouse, row.item, row.qty, amount=row.amount, moment=opening)
            put_bin_stock(organization, warehouse, row.item, row.qty, moment=opening)
        shipment.submit()
        defaults["basis_document"] = shipment.name
        if "inventory" not in values:
            shipped = shipment.inventory[0]
            defaults["inventory"] = [
                {"item": shipped.item, "qty": 1, "uom_doctype": "UOM", "uom": shipped.uom, "conversion_factor": 1}
            ]
    defaults.setdefault("basis_document_type", "Sales Shipment")
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_stock_transfer(**values):
    """Create and save a Stock Transfer between warehouses; `inventory` rows are dicts (item, qty, uom_doctype, uom)."""
    data = {
        "doctype": "Stock Transfer",
        "posting_date": "2026-11-10",
        "posting_time": "12:00:00",
        "operation_kind": "between_warehouses",
    }
    data.update(values)
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc
