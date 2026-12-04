# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Factories for purchases test data."""

import string

from beeone_app.tests.factories import make_tag

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None


def make_supplier_order_state(**values):
    """Create a Supplier Order State test record with a unique default title."""
    tag = make_tag(6, alphabet=string.ascii_lowercase + string.digits)
    state_group = values.get("state_group") or values.get("state_type") or "open"
    if state_group == "cancelled":
        state_group = "canceled"
    defaults = {
        "doctype": "Supplier Order State",
        "title": f"Supplier Order State {tag}",
        "state_group": state_group,
        "color": "#1e88e5",
        "deletion_mark": 0,
    }
    defaults.update(values)
    defaults["state_group"] = state_group

    if frappe and hasattr(frappe, "get_doc"):
        meta = frappe.get_meta("Supplier Order State")
        fieldnames = {f.fieldname for f in meta.fields}
        if "state_type" in defaults and "state_type" not in fieldnames:
            defaults.pop("state_type", None)

        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from beeone_app.purchases.doctype.supplier_order_state.supplier_order_state import SupplierOrderState
    return SupplierOrderState(defaults)


def _order_row(item, qty=2, price=10):
    """A row of the Supplier Order table `inventory`: the item's own unit and VAT rate, amounts counted by А2з (price without VAT)."""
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


def make_supplier_order(**values):
    """Create a valid Supplier Order: organization, supplier with a «with supplier» contract, accounting currency,
    an order state, a receiving warehouse, a department and one `inventory` row (qty 2, price 10)."""
    from beeone_app.tests.factories.company import make_business_unit, make_currency, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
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
            contract_kind="with_supplier",
            settlement_currency=currency,
        ).name
    rows = values.get("inventory")
    if rows is None:
        rows = [_order_row(make_item())]
    defaults = {
        "doctype": "Supplier Order",
        "posting_date": "2026-06-15",
        "organization": organization,
        "counterparty": counterparty,
        "contract": contract,
        "currency": currency,
        "exchange_rate": 1,
        "exchange_multiplicity": 1,
        "vat_taxation": "taxable",
        "order_state": values.get("order_state") or make_supplier_order_state().name,
        "receipt_warehouse": values.get("receipt_warehouse") or make_business_unit(unit_type="warehouse").name,
        "department": values.get("department") or make_business_unit(unit_type="department").name,
        "inventory": rows,
    }
    defaults.update(values)
    defaults["document_amount"] = values.get("document_amount", round(sum(r["total"] for r in rows), 2))
    defaults["vat_amount"] = values.get("vat_amount", round(sum(r["vat_amount"] for r in rows), 2))
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_purchase_receipt(**values):
    """Create a valid Purchase Receipt: organization, supplier with a «with supplier» contract, accounting currency,
    a warehouse, a department, a unique supplier document number and one `inventory` row (qty 2, price 10)."""
    from beeone_app.tests.factories.company import make_business_unit, make_currency, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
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
            contract_kind="with_supplier",
            settlement_currency=currency,
        ).name
    rows = values.get("inventory")
    if rows is None:
        rows = [_order_row(make_item())]
    defaults = {
        "doctype": "Purchase Receipt",
        "posting_date": "2026-06-15",
        "operation_kind": "from_supplier",
        "supplier_number": "ПН-" + make_tag(8, alphabet=string.ascii_lowercase + string.digits),
        "supplier_date": "2026-06-14",
        "organization": organization,
        "counterparty": counterparty,
        "contract": contract,
        "currency": currency,
        "exchange_rate": 1,
        "exchange_multiplicity": 1,
        "vat_taxation": "taxable",
        "warehouse": values.get("warehouse") or make_business_unit(unit_type="warehouse").name,
        "department": values.get("department") or make_business_unit(unit_type="department").name,
        "inventory": rows,
    }
    defaults.update(values)
    defaults["document_amount"] = values.get("document_amount", round(sum(r["total"] for r in rows), 2))
    defaults["vat_amount"] = values.get("vat_amount", round(sum(r["vat_amount"] for r in rows), 2))
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_supplier_return(**values):
    """Create a valid Supplier Return: organization, supplier with a «with supplier» contract, accounting currency,
    a warehouse, a department and one `inventory` row (qty 2, price 10)."""
    from beeone_app.tests.factories.company import make_business_unit, make_currency, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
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
            contract_kind="with_supplier",
            settlement_currency=currency,
        ).name
    rows = values.get("inventory")
    if rows is None:
        rows = [_order_row(make_item())]
    defaults = {
        "doctype": "Supplier Return",
        "posting_date": "2026-06-15",
        "operation_kind": "to_supplier",
        "organization": organization,
        "counterparty": counterparty,
        "contract": contract,
        "currency": currency,
        "exchange_rate": 1,
        "exchange_multiplicity": 1,
        "vat_taxation": "taxable",
        "warehouse": values.get("warehouse") or make_business_unit(unit_type="warehouse").name,
        "department": values.get("department") or make_business_unit(unit_type="department").name,
        "inventory": rows,
    }
    defaults.update(values)
    defaults["document_amount"] = values.get("document_amount", round(sum(r["total"] for r in rows), 2))
    defaults["vat_amount"] = values.get("vat_amount", round(sum(r["vat_amount"] for r in rows), 2))
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_supplier_invoice_for_payment(**values):
    """Create a valid Supplier Invoice for Payment: organization, supplier with a «with supplier» contract,
    accounting currency, a unique supplier number and one `inventory` row (qty 2, price 10)."""
    from beeone_app.tests.factories.company import make_currency, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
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
            contract_kind="with_supplier",
            settlement_currency=currency,
        ).name
    rows = values.get("inventory")
    if rows is None:
        rows = [_order_row(make_item())]
    defaults = {
        "doctype": "Supplier Invoice for Payment",
        "posting_date": "2026-06-15",
        "supplier_number": "РХ-" + make_tag(8, alphabet=string.ascii_lowercase + string.digits),
        "supplier_date": "2026-06-14",
        "organization": organization,
        "counterparty": counterparty,
        "contract": contract,
        "currency": currency,
        "exchange_rate": 1,
        "exchange_multiplicity": 1,
        "vat_taxation": "taxable",
        "due_date": "2026-06-30",
        "inventory": rows,
    }
    defaults.update(values)
    defaults["document_amount"] = values.get("document_amount", round(sum(r["total"] for r in rows), 2))
    defaults["vat_amount"] = values.get("vat_amount", round(sum(r["vat_amount"] for r in rows), 2))
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def _consignor_row(item, qty=2, price=10, commission_percent=10):
    """A row of the Consignor Report table `inventory`: the item's own unit and VAT rate, amounts counted by А12з."""
    row = _order_row(item, qty=qty, price=price)
    row["row_commission_percent"] = commission_percent
    row["row_commission_amount"] = round(row["total"] * commission_percent / 100, 2)
    return row


def make_consignor_report(**values):
    """Create a valid Consignor Report: organization, consignor with a «with consignor» contract, accounting currency,
    a department, the period 2026-05-01…2026-05-31 and one `inventory` row (qty 2, price 10, commission 10 %)."""
    from beeone_app.tests.factories.company import make_business_unit, make_currency, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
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
            contract_kind="with_consignor",
            settlement_currency=currency,
        ).name
    rows = values.get("inventory")
    if rows is None:
        rows = [_consignor_row(make_item())]
    defaults = {
        "doctype": "Consignor Report",
        "posting_date": "2026-06-01",
        "organization": organization,
        "counterparty": counterparty,
        "contract": contract,
        "period_from": "2026-05-01",
        "period_to": "2026-05-31",
        "department": values.get("department") or make_business_unit(unit_type="department").name,
        "currency": currency,
        "exchange_rate": 1,
        "exchange_multiplicity": 1,
        "vat_taxation": "taxable",
        "commission_percent": 10,
        "inventory": rows,
    }
    defaults.update(values)
    document_amount = round(sum(r["total"] for r in rows), 2)
    commission_amount = round(sum(r["row_commission_amount"] for r in rows), 2)
    defaults["document_amount"] = values.get("document_amount", document_amount)
    defaults["vat_amount"] = values.get("vat_amount", round(sum(r["vat_amount"] for r in rows), 2))
    defaults["commission_amount"] = values.get("commission_amount", commission_amount)
    defaults["payable_amount"] = values.get("payable_amount", round(document_amount - commission_amount, 2))
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_purchases_register_entry(**values):
    """Post one row into the «Purchases Register» by a new registrar and return the registrar.

    Missing organization, counterparty and item get new documents; `date` sets the posting date. The resources are
    stored as given (negative values are returns).
    """
    from datetime import timedelta

    from frappe.beeone.registers.posting import Moment
    from frappe.beeone.registers.record_set import RecordSet, register_write
    from frappe.utils import get_datetime, getdate, now_datetime

    from beeone_app.tests.factories.company import make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty
    from beeone_app.tests.factories.inventory import REGISTER_FIXTURE, _ensure_register_fixture
    from beeone_app.tests.factories.products import make_item

    row = dict(values)
    when = row.pop("date", None)
    if not row.get("organization"):
        row["organization"] = make_organization().name
    if not row.get("counterparty"):
        row["counterparty"] = make_counterparty().name
    if not row.get("item"):
        row["item"] = make_item().name

    _ensure_register_fixture()
    now = now_datetime()
    day = getdate(when) if when else getdate(now)
    registrar = frappe.get_doc(
        {"doctype": REGISTER_FIXTURE, "register": "Purchases Register", "posting_date": day, "posting_time": now.time()}
    ).insert(ignore_permissions=True)
    registrar.submit()
    moment = Moment(day, timedelta(0), get_datetime(now), registrar.name)
    with register_write():
        RecordSet("Purchases Register", REGISTER_FIXTURE, registrar.name, moment=moment).append([row])
    return registrar


def make_customs_import_declaration(**values):
    """Create a valid Customs Import Declaration: organization, a foreign supplier, a customs office with a contract
    and one `goods` row (customs value 1000, duty 5 %, import VAT 20 %) on a fresh Purchase Receipt row."""
    from beeone_app.tests.factories.company import make_business_unit, make_currency, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
    from beeone_app.tests.factories.products import make_item

    organization = values.get("organization") or make_organization().name
    supplier = values.get("supplier") or make_counterparty().name
    customs = values.get("customs") or make_counterparty().name
    currency = make_currency("UAH").name
    if "customs_contract" in values:
        customs_contract = values["customs_contract"]
    else:
        customs_contract = make_counterparty_contract(
            counterparty=customs,
            organization=organization,
            contract_kind="other",
            settlement_currency=currency,
        ).name
    rows = values.get("goods")
    if rows is None:
        item = make_item()
        receipt = make_purchase_receipt(organization=organization, counterparty=supplier)
        vat_rate = frappe.db.get_value("VAT Rate", {}, "name")
        rows = [
            {
                "purchase_receipt": receipt.name,
                "item": item.name,
                "warehouse": make_business_unit(unit_type="warehouse").name,
                "quantity": 1,
                "customs_code": "0123456789",
                "customs_value": 1000,
                "duty_rate": 5,
                "duty_amount": 50,
                "vat_rate": vat_rate,
                "vat_amount": 210,
            }
        ]
    defaults = {
        "doctype": "Customs Import Declaration",
        "posting_date": "2026-06-15",
        "organization": organization,
        "reflect_in_ledger": 1,
        "declaration_number": f"UA100/2026/{make_tag(6, alphabet=string.digits)}",
        "supplier": supplier,
        "customs": customs,
        "customs_contract": customs_contract,
        "goods": rows,
    }
    defaults.update(values)
    defaults["duty_total"] = values.get("duty_total", round(sum(r["duty_amount"] for r in rows), 2))
    defaults["vat_total"] = values.get("vat_total", round(sum(r["vat_amount"] for r in rows), 2))
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc
