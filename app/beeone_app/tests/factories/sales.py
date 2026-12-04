# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Фабрики тестових даних для підсистеми продажів."""

from beeone_app.tests.factories import make_tag

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None


def make_customer_order_state(**values):
    """Створює Customer Order State з унікальним кодом і назвою."""
    tag = make_tag(6)
    defaults = {
        "doctype": "Customer Order State",
        "code": tag[:9],
        "title": f"Customer order state {tag}",
        "state_group": "open",
        "color": None,
        "sort_order": 0,
        "for_work_orders": 0,
        "comment": None,
        "deletion_mark": 0,
        "predefined_id": None,
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from beeone_app.sales.doctype.customer_order_state.customer_order_state import CustomerOrderState

    return CustomerOrderState(defaults)


def _order_line(item, qty=2, price=10):
    """A line of a Customer Order table: the item's own unit and VAT rate, amounts counted by А2 (price without VAT)."""
    rate = frappe.db.get_value("VAT Rate", item.vat_rate, "rate") or 0
    amount = round(qty * price, 2)
    vat_amount = round(amount * rate / 100, 2)
    return {
        "item": item.name,
        "qty": qty,
        "uom_doctype": "UOM",
        "uom": item.stock_uom,
        "conversion_factor": 1,
        "price": price,
        "amount": amount,
        "vat_rate": item.vat_rate,
        "vat_amount": vat_amount,
        "total": round(amount + vat_amount, 2),
    }


def make_customer_order(**values):
    """Create a valid Customer Order: organization, customer with a «with customer» contract, accounting currency,
    state, department and one inventory row; `operation_kind="work_order"` adds a row to `works` and `performers`."""
    from beeone_app.tests.factories.company import make_business_unit, make_currency, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
    from beeone_app.tests.factories.payroll import make_employee
    from beeone_app.tests.factories.products import make_item

    organization = values.get("organization") or make_organization().name
    counterparty = values.get("counterparty") or make_counterparty().name
    currency = values.get("currency") or make_currency("UAH").name
    if "contract" in values:
        contract = values["contract"]
    else:
        contract = make_counterparty_contract(
            counterparty=counterparty,
            organization=organization,
            contract_kind="with_customer",
            settlement_currency=currency,
        ).name
    defaults = {
        "doctype": "Customer Order",
        "operation_kind": "sale",
        "posting_date": "2026-06-15",
        "organization": organization,
        "counterparty": counterparty,
        "contract": contract,
        "currency": currency,
        "exchange_rate": 1,
        "exchange_multiplicity": 1,
        "vat_taxation": "taxable",
        "order_state": values.get("order_state") or make_customer_order_state().name,
        "department": values.get("department") or make_business_unit(unit_type="department").name,
    }
    if values.get("operation_kind") == "work_order":
        from beeone_app.tests.factories.company import enable_options

        # the kind «Замовлення-наряд» is available only with the option of work orders (PRD-006)
        enable_options("use_work_orders")
        service = make_item(item_type="service")
        material = make_item()
        defaults.update(
            work_start="2026-06-15 09:00:00",
            work_end="2026-06-15 11:00:00",
            works=[{**_order_line(service), "duration_hours": 2}],
            materials=[{**_order_line(material), "source_kind": "own"}],
            performers=[
                {
                    # a performer works in the organization of the order (docs/продажі/замовлення-покупця.md, «Виконавці»)
                    "employee": make_employee(organization=organization).name,
                    "line_start": "2026-06-15 09:00:00",
                    "line_end": "2026-06-15 11:00:00",
                    "hours": 2,
                }
            ],
        )
    else:
        defaults["inventory"] = [_order_line(make_item())]
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_invoice_for_payment(**values):
    """Create a valid Sales Invoice for Payment: organization, customer with a «with customer» contract,
    accounting currency, a bank account of the organization, due_date = date + 3 days and one inventory row
    (qty 1, price 100, VAT rate «Без ПДВ»)."""
    from frappe.utils import add_days

    from beeone_app.tests.factories.company import make_bank_account, make_currency, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
    from beeone_app.tests.factories.products import make_item, make_vat_rate

    organization = values.get("organization") or make_organization().name
    counterparty = values.get("counterparty") or make_counterparty().name
    currency = values.get("currency") or make_currency("UAH").name
    posting_date = values.get("posting_date") or "2026-06-15"
    if "contract" in values:
        contract = values["contract"]
    else:
        contract = make_counterparty_contract(
            counterparty=counterparty,
            organization=organization,
            contract_kind="with_customer",
            settlement_currency=currency,
        ).name
    bank_account = values.get("bank_account") or make_bank_account(owner=organization, currency=currency).name
    no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or make_vat_rate(
        vat_kind="not_object", rate=0
    ).name
    item = make_item(vat_rate=no_vat)
    defaults = {
        "doctype": "Sales Invoice for Payment",
        "posting_date": posting_date,
        "organization": organization,
        "counterparty": counterparty,
        "contract": contract,
        "currency": currency,
        "exchange_rate": 1,
        "exchange_multiplicity": 1,
        "vat_taxation": "taxable",
        "bank_account": bank_account,
        "due_date": add_days(posting_date, 3),
        "inventory": [
            {
                "item": item.name,
                "qty": 1,
                "uom_doctype": "UOM",
                "uom": item.stock_uom,
                "conversion_factor": 1,
                "price": 100,
                "amount": 100,
                "vat_rate": no_vat,
                "vat_amount": 0,
                "total": 100,
            }
        ],
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def _enable_fixed_assets(make_currency):
    """The «Майно» table of a shipment needs the functional option of fixed assets accounting."""
    settings = frappe.get_doc("BeeOne Settings")
    if settings.use_fixed_assets:
        return
    if not settings.accounting_currency:
        settings.accounting_currency = make_currency().name
    if not settings.accounting_start_date:
        settings.accounting_start_date = "2026-01-01"
    settings.use_fixed_assets = 1
    settings.save(ignore_permissions=True)


def make_sales_shipment(operation_kind="sale", rows=None, assets=None, submit=False, **values):
    """Create a valid Sales Shipment: organization, customer with a «with customer» contract, accounting currency,
    a warehouse and a department, a business line and one inventory row of own stock (qty 1, price 100, no VAT);
    `rows` and `assets` replace the table rows. Not posted unless `submit`."""
    from beeone_app.tests.factories.company import make_business_unit, make_currency, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
    from beeone_app.tests.factories.finance import make_business_line
    from beeone_app.tests.factories.products import make_item, make_vat_rate

    _enable_fixed_assets(make_currency)
    organization = values.get("organization") or make_organization().name
    counterparty = values.get("counterparty") or make_counterparty().name
    currency = values.get("currency") or make_currency("UAH").name
    if "contract" in values:
        contract = values["contract"]
    else:
        contract = make_counterparty_contract(
            counterparty=counterparty,
            organization=organization,
            contract_kind="with_customer",
            settlement_currency=currency,
        ).name
    if rows is None:
        no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or make_vat_rate(
            vat_kind="not_object", rate=0
        ).name
        item = make_item(vat_rate=no_vat)
        rows = [
            {
                "item": item.name,
                "stock_owner": "own",
                "qty": 1,
                "uom_doctype": "UOM",
                "uom": item.stock_uom,
                "conversion_factor": 1,
                "price": 100,
                "amount": 100,
                "vat_rate": no_vat,
                "vat_amount": 0,
                "total": 100,
            }
        ]
    defaults = {
        "doctype": "Sales Shipment",
        "operation_kind": operation_kind,
        "posting_date": "2026-06-15",
        "organization": organization,
        "counterparty": counterparty,
        "contract": contract,
        "currency": currency,
        "exchange_rate": 1,
        "exchange_multiplicity": 1,
        "vat_taxation": "taxable",
        "warehouse": make_business_unit(unit_type="warehouse").name,
        "department": make_business_unit(unit_type="department").name,
        "business_line": make_business_line().name,
        "inventory": rows,
        "assets": assets or [],
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    if submit:
        doc.submit()
    return doc


def make_service_act(rows=None, submit=False, **values):
    """Create a valid Service Act: organization, customer with a «with customer» contract, accounting currency,
    a department, a business line and one `services` row of a service item (qty 1, price 100, no VAT).
    `rows` replaces the table rows. Not posted unless `submit`."""
    from beeone_app.tests.factories.company import make_business_unit, make_currency, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
    from beeone_app.tests.factories.finance import make_business_line
    from beeone_app.tests.factories.products import make_item, make_vat_rate

    organization = values.get("organization") or make_organization().name
    counterparty = values.get("counterparty") or make_counterparty().name
    currency = values.get("currency") or make_currency("UAH").name
    if "contract" in values:
        contract = values["contract"]
    else:
        contract = make_counterparty_contract(
            counterparty=counterparty,
            organization=organization,
            contract_kind="with_customer",
            settlement_currency=currency,
        ).name
    if rows is None:
        no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or make_vat_rate(
            vat_kind="not_object", rate=0
        ).name
        item = make_item(vat_rate=no_vat, item_type="service")
        rows = [
            {
                "item": item.name,
                "qty": 1,
                "uom_doctype": "UOM",
                "uom": item.stock_uom,
                "conversion_factor": 1,
                "price": 100,
                "amount": 100,
                "vat_rate": no_vat,
                "vat_amount": 0,
                "total": 100,
            }
        ]
    defaults = {
        "doctype": "Service Act",
        "posting_date": "2026-06-15",
        "organization": organization,
        "counterparty": counterparty,
        "contract": contract,
        "currency": currency,
        "exchange_rate": 1,
        "exchange_multiplicity": 1,
        "vat_taxation": "taxable",
        "department": make_business_unit(unit_type="department").name,
        "business_line": make_business_line().name,
        "services": rows,
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    if submit:
        doc.submit()
    return doc


def make_customer_return(rows=None, submit=False, **values):
    """Create a valid Customer Return: organization, customer with a «with customer» contract (a «with commission
    agent» one for `operation_kind='from_commission_agent'`), accounting currency, a warehouse, a department, a
    business line and one `inventory` row (qty 1, price 100, no VAT). `rows` replaces the table rows.
    Not posted unless `submit`."""
    from beeone_app.tests.factories.company import make_business_unit, make_currency, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
    from beeone_app.tests.factories.finance import make_business_line
    from beeone_app.tests.factories.products import make_item, make_vat_rate

    operation_kind = values.get("operation_kind", "from_customer")
    organization = values.get("organization") or make_organization().name
    counterparty = values.get("counterparty") or make_counterparty().name
    currency = values.get("currency") or make_currency("UAH").name
    if "contract" in values:
        contract = values["contract"]
    else:
        contract = make_counterparty_contract(
            counterparty=counterparty,
            organization=organization,
            contract_kind="with_commission_agent" if operation_kind == "from_commission_agent" else "with_customer",
            settlement_currency=currency,
        ).name
    if rows is None:
        no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or make_vat_rate(
            vat_kind="not_object", rate=0
        ).name
        item = make_item(vat_rate=no_vat)
        rows = [
            {
                "item": item.name,
                "qty": 1,
                "uom_doctype": "UOM",
                "uom": item.stock_uom,
                "conversion_factor": 1,
                "price": 100,
                "amount": 100,
                "vat_rate": no_vat,
                "vat_amount": 0,
                "total": 100,
            }
        ]
    defaults = {
        "doctype": "Customer Return",
        "operation_kind": operation_kind,
        "posting_date": "2026-06-15",
        "organization": organization,
        "counterparty": counterparty,
        "contract": contract,
        "currency": currency,
        "exchange_rate": 1,
        "exchange_multiplicity": 1,
        "vat_taxation": "taxable",
        "warehouse": make_business_unit(unit_type="warehouse").name,
        "department": make_business_unit(unit_type="department").name,
        "business_line": make_business_line().name,
        "inventory": rows,
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    if submit:
        doc.submit()
    return doc


def make_customer_orders_register_row(
    order, item, qty, direction="receipt", item_variant=None, shipment_date=None, organization=None
):
    """Post one movement into «Customer Orders Register» by a test registrar and return the registrar.

    `order` is a Customer Order (name or document), made by `make_customer_order`; `direction` is 'receipt' or
    'expense' (the quantity is stored with a minus sign for an expense). The organization is the one of the order.
    """
    from beeone_app.tests.factories.inventory import put_record

    order_name = getattr(order, "name", order)
    values = {
        "organization": organization or frappe.db.get_value("Customer Order", order_name, "organization"),
        "customer_order": order_name,
        "item": getattr(item, "name", item),
        "item_variant": item_variant,
        "qty": qty,
        "shipment_date": shipment_date,
    }
    return put_record("Customer Orders Register", direction, **values)


def make_invoices_register_row(invoice, amount, direction="receipt", organization=None):
    """Post one movement into «Invoices for Payment Register» by a test registrar and return the registrar.

    `invoice` is a Sales Invoice for Payment (name or document), made by `make_invoice_for_payment`; `direction` is
    'receipt' (invoiced) or 'expense' (paid; the amount is stored with a minus sign). The organization, counterparty,
    currency and due date are the ones of the invoice.
    """
    from beeone_app.tests.factories.inventory import put_record

    invoice_name = getattr(invoice, "name", invoice)
    organization_value, counterparty, currency, due_date = frappe.db.get_value(
        "Sales Invoice for Payment", invoice_name, ["organization", "counterparty", "currency", "due_date"]
    )
    values = {
        "organization": organization or organization_value,
        "invoice": invoice_name,
        "counterparty": counterparty,
        "currency": currency,
        "amount": amount,
        "due_date": due_date,
    }
    return put_record("Invoices for Payment Register", direction, **values)


def make_sales_register_row(sales_document, item, qty, amount, direction="receipt", **values):
    """Post one movement into «Sales Register» by a test registrar and return the registrar.

    `sales_document` is a Sales Shipment (name or document); `direction` is 'receipt' (sale) or 'expense' (return:
    the resources are stored with a minus sign). The organization, counterparty and currency are the ones of the
    document; further resources (`vat_amount`, `cost`…) and dimensions are passed as `values`.
    """
    from beeone_app.tests.factories.inventory import put_record

    doc = sales_document if hasattr(sales_document, "doctype") else frappe.get_doc("Sales Shipment", sales_document)
    row = {
        "organization": doc.organization,
        "sales_document_type": doc.doctype,
        "sales_document": doc.name,
        "counterparty": doc.get("counterparty"),
        "currency": doc.get("currency"),
        "item": getattr(item, "name", item),
        "qty": qty,
        "amount": amount,
    }
    row.update(values)
    return put_record("Sales Register", direction, **row)
