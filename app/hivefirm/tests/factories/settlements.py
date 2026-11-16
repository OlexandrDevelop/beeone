"""Factories for settlements test data."""

import frappe

REGISTER = "Customer Settlements"


def make_customer_settlements_row(
    counterparty,
    contract,
    amount,
    amount_currency=None,
    settlement_type="debt",
    direction="receipt",
    settlement_document=None,
    customer_order=None,
    posting_date=None,
):
    """Post one movement into «Customer Settlements» by a test registrar and return the registrar.

    `direction` is 'receipt' or 'expense' (the resources are stored with a minus sign for an expense);
    `amount_currency` is `amount` by default. `settlement_document` is a (doctype, name) pair or None;
    the organization is the one of the contract.
    """
    from datetime import timedelta

    from frappe.beeone.registers.posting import Moment
    from frappe.utils import get_datetime, getdate

    from hivefirm.tests.factories.inventory import put_record

    values = {
        "organization": frappe.db.get_value("Counterparty Contract", contract, "organization"),
        "counterparty": counterparty,
        "contract": contract,
        "settlement_type": settlement_type,
        "amount": amount,
        "amount_currency": amount if amount_currency is None else amount_currency,
        "customer_order": customer_order,
    }
    if settlement_document:
        values["settlement_document_type"], values["settlement_document"] = settlement_document
    moment = None
    if posting_date:
        day = getdate(posting_date)
        moment = Moment(day, timedelta(0), get_datetime(day), "")
    return put_record(REGISTER, direction, moment=moment, **values)


def make_supplier_settlements_row(
    counterparty,
    contract,
    amount,
    amount_currency=None,
    settlement_type="debt",
    direction="receipt",
    settlement_document=None,
    supplier_order=None,
    posting_date=None,
):
    """Post one movement into «Supplier Settlements» by a test registrar and return the registrar.

    `direction` is 'receipt' or 'expense' (the resources are stored with a minus sign for an expense);
    `amount_currency` is `amount` by default. `settlement_document` is a (doctype, name) pair or None;
    the organization is the one of the contract.
    """
    from datetime import timedelta

    from frappe.beeone.registers.posting import Moment
    from frappe.utils import get_datetime, getdate

    from hivefirm.tests.factories.inventory import put_record

    values = {
        "organization": frappe.db.get_value("Counterparty Contract", contract, "organization"),
        "counterparty": counterparty,
        "contract": contract,
        "settlement_type": settlement_type,
        "amount": amount,
        "amount_currency": amount if amount_currency is None else amount_currency,
        "supplier_order": supplier_order,
    }
    if settlement_document:
        values["settlement_document_type"], values["settlement_document"] = settlement_document
    moment = None
    if posting_date:
        day = getdate(posting_date)
        moment = Moment(day, timedelta(0), get_datetime(day), "")
    return put_record("Supplier Settlements", direction, moment=moment, **values)
