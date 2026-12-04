# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Factories for retail test data (Fiscal Device Setting, POS Register, POS Shift)."""

import frappe
from beeone_app.tests.factories import make, make_tag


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
    from beeone_app.tests.factories.company import make_currency

    organization = values.get("organization") or make("Organization").name
    store = values.get("store") or make("Business Unit", unit_type="retail_store", retail_point_kind="automated").name
    # the customer of a register is the predefined «Роздрібний покупець» (pos_register_form._check_customer)
    customer = values.get("retail_customer") or frappe.db.get_value("Counterparty", {"predefined_id": "retail_customer"}) or make("Counterparty", predefined_id="retail_customer").name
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
        # the price type of a register: for sale, the amount includes VAT, in the currency of the register (pos_register_form)
        "price_type": values.get("price_type")
        or make("Price Type", for_sale=1, amount_includes_vat=1, currency=values.get("currency") or make_currency("UAH").name).name,
        "retail_customer": customer,
        "retail_contract": values.get("retail_contract")
        or make("Counterparty Contract", counterparty=customer, organization=organization).name,
        "business_line": values.get("business_line") or make("Business Line").name,
    }
    data.update(values)
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc


def make_pos_shift(**values):
    """Create an open POS Shift on a register (made if not given); the cashier is a user of the register's «Касири» table
    (a new one has the role «Касир», ROZ-003 «Користувач … не має ролі „Касир“»)."""
    from beeone_app.tests.factories.company import make_user

    register = values.get("pos_register")
    if register is None:
        user = values.get("cashier") or make_user(roles=["Касир"]).name
        register = make_pos_register(cashiers=[{"user": user, "can_close_shift": 1}]).name
    elif hasattr(register, "name"):
        register = register.name
    register_doc = frappe.get_doc("POS Register", register)
    cashier = values.get("cashier") or (register_doc.cashiers[0].user if register_doc.cashiers else make_user(roles=["Касир"]).name)
    data = {
        "doctype": "POS Shift",
        "posting_date": frappe.utils.today(),
        "posting_time": "08:00:00",
        "organization": register_doc.organization,
        "pos_register": register_doc.name,
        "store": register_doc.store,
        "cashier": cashier,
        "shift_state": "open",
        "fiscal_mode": "online",
        "opening_cash": 0,
    }
    data.update(values)
    data["pos_register"] = register_doc.name
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc


def make_closed_pos_shift(**values):
    """Create a closed POS Shift with a Z-report number and the time of closing."""
    data = {
        "shift_state": "closed",
        "z_report_no": "Z" + make_tag(8, "0123456789"),
        "closed_at": frappe.utils.now_datetime(),
        "counted_cash": 0,
    }
    data.update(values)
    return make_pos_shift(**data)


def make_pos_receipt(**values):
    """Create a draft POS Receipt in a new open shift: data of the register, one stock item, one cash payment."""
    from beeone_app.tests.factories.company import make_user
    from beeone_app.tests.factories.products import make_item, make_vat_rate

    shift = values.get("shift")
    if shift is None:
        # a register made earlier lends its organization, customer, contract, store, price type, business line,
        # currency and cashier: making them anew is the slowest part of a register
        borrowed = {}
        user = None
        previous = frappe.get_all(
            "POS Register",
            fields=["name", "organization", "store", "retail_customer", "retail_contract", "price_type", "business_line", "currency"],
            order_by="creation desc",
            limit=1,
            ignore_permissions=True,
        )
        if previous:
            lender = previous[0].pop("name")
            borrowed = {key: value for key, value in previous[0].items() if value}
            user = frappe.db.get_value("POS Register Cashier", {"parent": lender, "parenttype": "POS Register"}, "user")
        user = user or make_user(roles=["Касир"]).name
        register = make_pos_register(cashiers=[{"user": user, "can_close_shift": 1}], **borrowed)
        shift = make_pos_shift(pos_register=register.name, cashier=user).name
    elif hasattr(shift, "name"):
        shift = shift.name
    shift_doc = frappe.get_doc("POS Shift", shift)
    register = frappe.get_doc("POS Register", shift_doc.pos_register)
    no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or make_vat_rate(vat_kind="not_object", rate=0).name
    item = make_item(vat_rate=no_vat)
    data = {
        "doctype": "POS Receipt",
        "posting_date": frappe.utils.today(),
        "posting_time": "09:00:00",
        "organization": register.organization,
        "pos_register": register.name,
        "shift": shift,
        "store": register.store,
        "warehouse": register.warehouse,
        "cashier": shift_doc.cashier,
        "counterparty": register.retail_customer,
        "contract": register.retail_contract,
        "price_type": register.price_type,
        "currency": register.currency,
        # a new organization is not a VAT payer and the row has no VAT (ROZ-008 «Організація не платник ПДВ»)
        "vat_taxation": "not_taxable",
        "business_line": register.business_line,
        "inventory": [
            {
                "item": item.name,
                "qty": 1,
                "uom": item.stock_uom,
                "conversion_factor": 1,
                "price": 100,
                "amount": 100,
                "vat_rate": no_vat,
                "vat_amount": 0,
                "total": 100,
            }
        ],
        "payments": [{"payment_kind": "cash", "amount": 100}],
    }
    data.update(values)
    data["shift"] = shift
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc


def make_fiscalized_pos_receipt(**values):
    """Create a posted POS Receipt fiscalized by the emulator (fiscal code EMU-0001-1-00001)."""
    data = {
        "receipt_status": "fiscalized",
        "fiscal_code": "EMU-0001-1-00001",
        "fiscal_datetime": frappe.utils.now_datetime(),
    }
    data.update(values)
    doc = make_pos_receipt(**data)
    # the receipt writes off the stock of its rows (docs/роздріб/чек.md): the factory puts it on the warehouse first
    from beeone_app.tests.factories.inventory import put_stock

    for row in doc.inventory:
        put_stock(doc.organization, doc.warehouse, row.item, row.qty, amount=row.amount)
    doc.submit()
    return doc


def make_pos_cash_balance(pos_register, amount, shift=None):
    """Add `amount` to the register «POS Cash Register» of a POS Register (name or document) by a helper registrar."""
    from beeone_app.tests.factories.inventory import put_record

    register = frappe.get_doc("POS Register", getattr(pos_register, "name", pos_register))
    return put_record(
        "POS Cash Register",
        "receipt",
        organization=register.organization,
        pos_register=register.name,
        currency=register.currency,
        shift=getattr(shift, "name", shift),
        amount=amount,
        movement_kind="service_in",
    )
