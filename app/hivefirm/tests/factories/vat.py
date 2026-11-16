# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Фабрики тестових даних для підсистеми ПДВ."""

import frappe


def make_vat_first_event_entry(**values):
    """Post one movement into «VAT First Event» by a test registrar and return the registrar.

    `movement` is 'receipt' (default) or 'expense' (the resources are stored with a minus sign). Missing values are
    made: a customer contract (organization, counterparty, contract), a Sales Shipment as the first-event document,
    a VAT rate; direction 'issued', event kind 'goods_shipment', base 100, VAT 20.
    """
    from hivefirm.tests.factories.counterparties import make_counterparty_contract
    from hivefirm.tests.factories.inventory import put_record
    from hivefirm.tests.factories.products import make_vat_rate

    movement = values.pop("movement", "receipt")
    row = dict(values)
    if not row.get("contract"):
        contract = make_counterparty_contract(contract_kind="with_customer")
        row.setdefault("organization", contract.organization)
        row.setdefault("counterparty", contract.counterparty)
        row["contract"] = contract.name
    else:
        contract = frappe.db.get_value(
            "Counterparty Contract", row["contract"], ["organization", "counterparty"], as_dict=True
        )
        row.setdefault("organization", contract.organization)
        row.setdefault("counterparty", contract.counterparty)
    if not row.get("event_document"):
        from hivefirm.tests.factories.sales import make_sales_shipment

        row["event_document_type"] = "Sales Shipment"
        row["event_document"] = make_sales_shipment(
            organization=row["organization"], counterparty=row["counterparty"], contract=row["contract"]
        ).name
    row.setdefault("vat_rate", make_vat_rate().name)
    row.setdefault("direction", "issued")
    row.setdefault("event_kind", "goods_shipment")
    row.setdefault("base", 100)
    row.setdefault("vat_amount", 20)
    return put_record("VAT First Event", movement, **row)
