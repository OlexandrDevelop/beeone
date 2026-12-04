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

    from beeone_app.tests.factories.inventory import put_record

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

    from beeone_app.tests.factories.inventory import put_record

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


def _debt_offset_contract(counterparty, organization, contract_kind, currency):
    from beeone_app.tests.factories.counterparties import make_counterparty_contract

    return make_counterparty_contract(
        counterparty=counterparty,
        organization=organization,
        contract_kind=contract_kind,
        settlement_currency=currency,
    ).name


def make_debt_offset(**values):
    """Create a valid Debt Offset (`counter_claims` by default): a new organization, a counterparty that is both a
    customer and a supplier, one «with customer» and one «with supplier» contract in the accounting currency and
    one row of 100 in `customer_debts` and `supplier_debts` each. `operation_kind="debt_transfer"` builds one row
    in `debt_transfers` (customer ledger, the debt moves to a second counterparty), `"inter_organization"` a second organization with its own counterparty and mirror contracts.
    `advance_offset` is not built: its rows need payment documents that do not exist yet.
    Any header field can be overridden; explicit table values replace the default rows."""
    from beeone_app.tests.factories.company import make_currency, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty

    kind = values.get("operation_kind", "counter_claims")
    organization = values.get("organization") or make_organization().name
    counterparty = values.get("counterparty") or make_counterparty(is_customer=1, is_supplier=1).name
    currency = make_currency("UAH").name
    customer_contract = _debt_offset_contract(counterparty, organization, "with_customer", currency)
    defaults = {
        "doctype": "Debt Offset",
        "operation_kind": kind,
        "posting_date": "2026-06-15",
        "posting_time": "12:00:00",
        "organization": organization,
        "counterparty": counterparty,
    }
    if kind in ("counter_claims", "inter_organization"):
        supplier_contract = _debt_offset_contract(counterparty, organization, "with_supplier", currency)
        customer_row = {"contract": customer_contract, "settlement_type": "debt", "settlement_amount": 100, "amount": 100}
        supplier_row = {"contract": supplier_contract, "settlement_type": "debt", "settlement_amount": 100, "amount": 100}
        if kind == "inter_organization":
            second_organization = values.get("second_organization") or make_organization().name
            second_counterparty = values.get("second_counterparty") or make_counterparty(is_customer=1, is_supplier=1).name
            defaults["second_organization"] = second_organization
            defaults["second_counterparty"] = second_counterparty
            customer_row["mirror_contract"] = _debt_offset_contract(
                second_counterparty, second_organization, "with_supplier", currency
            )
            supplier_row["mirror_contract"] = _debt_offset_contract(
                second_counterparty, second_organization, "with_customer", currency
            )
        defaults["customer_debts"] = [customer_row]
        defaults["supplier_debts"] = [supplier_row]
    elif kind == "debt_transfer":
        target = values.get("target_counterparty") or make_counterparty(is_customer=1, is_supplier=1).name
        defaults.pop("counterparty")
        defaults["debt_transfers"] = [
            {
                "ledger_kind": "customer",
                "from_counterparty": counterparty,
                "from_contract": customer_contract,
                "settlement_type": "debt",
                "to_counterparty": target,
                "to_contract": _debt_offset_contract(target, organization, "with_customer", currency),
                "settlement_amount": 100,
            }
        ]
    values.pop("target_counterparty", None)
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_packaging_return(**values):
    """Create a valid Packaging Return («from_customer» by default): a new organization, a counterparty with a
    «with customer» (or «with supplier» for `to_supplier`) contract, a warehouse and one packaging row of 1.
    Any header field can be overridden; an explicit `packaging` replaces the default row."""
    from beeone_app.tests.factories.company import make_business_unit, make_currency, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty
    from beeone_app.tests.factories.products import make_item

    kind = values.get("operation_kind", "from_customer")
    organization = values.get("organization") or make_organization().name
    counterparty = values.get("counterparty") or make_counterparty(is_customer=1, is_supplier=1).name
    contract = values.get("contract") or _debt_offset_contract(
        counterparty, organization, "with_supplier" if kind == "to_supplier" else "with_customer", make_currency("UAH").name
    )
    defaults = {
        "doctype": "Packaging Return",
        "operation_kind": kind,
        "posting_date": "2026-06-15",
        "posting_time": "12:00:00",
        "organization": organization,
        "reflect_in_ledger": 1,
        "counterparty": counterparty,
        "contract": contract,
        "warehouse": values.get("warehouse") or make_business_unit().name,
    }
    if "packaging" not in values:
        defaults["packaging"] = [{"item": make_item(is_returnable_packaging=1).name, "quantity": 1}]
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc
