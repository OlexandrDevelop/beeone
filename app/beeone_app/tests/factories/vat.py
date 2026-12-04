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
    from beeone_app.tests.factories.counterparties import make_counterparty_contract
    from beeone_app.tests.factories.inventory import put_record
    from beeone_app.tests.factories.products import make_vat_rate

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
        from beeone_app.tests.factories.sales import make_sales_shipment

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


def make_tax_invoice(summary=False, **values):
    """Create a valid, unposted «Tax Invoice» (PDV-005).

    Ordinary (default): operation «shipment», a customer contract (organization, counterparty, contract), the buyer
    data, a Sales Shipment as the base and first-event document and one row of 100 + 20 % VAT.
    `summary=True`: kind «summary», operation «summary_month», no counterparty, reason «other» and one row in `bases`.
    Any header value or the tables `items` / `bases` can be overridden. The internal name and the invoice number are
    unique on a shared stack. A new organization has an ІПН and is a VAT payer by its accounting policy (PDV-005).
    """
    import secrets

    from beeone_app.tests.factories import make_tag
    from beeone_app.tests.factories.company import make_accounting_policy, make_currency, make_organization
    from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
    from beeone_app.tests.factories.products import make_vat_rate
    from beeone_app.tests.factories.sales import make_sales_shipment

    organization = values.get("organization")
    if not organization:
        vat_number = "4" + "".join(secrets.choice("0123456789") for _ in range(11))
        organization = make_organization(vat_number=vat_number).name
        make_accounting_policy(organization=organization, vat_payer=1, vat_return_periodicity="month")
    currency = values.get("currency") or make_currency("UAH").name
    today = frappe.utils.today()
    doc = {
        "doctype": "Tax Invoice",
        "posting_date": today,
        "invoice_date": today,
        "organization": organization,
        "currency": currency,
        "exchange_rate": 1,
        "erpn_status": "not_registered",
        # «<порядковий №>/<філія>» (docs/пдв/податкова-накладна.md): the number before «/» is counted on as an integer
        "invoice_number": f"{secrets.randbelow(9 * 10**8) + 10**8}/1",
    }
    vat_rate = values.get("vat_rate") or make_vat_rate().name
    if summary:
        shipment = make_sales_shipment(organization=organization, currency=currency)
    else:
        # the buyer is a VAT payer with an ІПН and the base shipment is under its contract (PDV-005 checks at save)
        buyer_tin = "".join(secrets.choice("0123456789") for _ in range(12))
        contract = values.get("contract") or make_counterparty_contract(
            counterparty=make_counterparty(itn=buyer_tin).name, organization=organization,
            contract_kind="with_customer", settlement_currency=currency,
        ).name
        counterparty = values.get("counterparty") or frappe.db.get_value(
            "Counterparty Contract", contract, "counterparty"
        )
        # the shipment of today: the invoice of today is not before its first event and within the term of the register
        shipment = make_sales_shipment(
            organization=organization, counterparty=counterparty, contract=contract, currency=currency,
            posting_date=today,
        )
    if summary:
        doc.update(tax_invoice_kind="summary", operation_kind="summary_month", no_invoice_reason="other")
        doc["items"] = [_tax_invoice_row(vat_rate, shipment.name)]
        doc["bases"] = [
            {
                "document_type": "Sales Shipment",
                "document": shipment.name,
                "document_date": today,
                "document_amount": 120,
                "document_vat": 20,
            }
        ]
        doc.update(total_base=100, total_vat=20, total_amount=120)
    else:
        doc.update(
            tax_invoice_kind="ordinary",
            operation_kind="shipment",
            counterparty=counterparty,
            contract=contract,
            first_event_kind="goods_shipment",
            base_document_type="Sales Shipment",
            base_document=shipment.name,
            buyer_tin=buyer_tin,
            buyer_name="Покупець " + make_tag(),
        )
        doc["items"] = [_tax_invoice_row(vat_rate, shipment.name)]
        doc.update(total_base=100, total_vat=20, total_amount=120)
    doc.update({k: v for k, v in values.items() if k not in ("vat_rate",)})
    return frappe.get_doc(doc).insert(ignore_permissions=True)


def _tax_invoice_row(vat_rate, event_document):
    return {
        "item_description": "Товар для ПН",
        "uktzed_code": "8471",
        "qty": 1,
        "price": 100,
        "vat_rate": vat_rate,
        "base": 100,
        "vat_amount": 20,
        "total": 120,
        "event_document_type": "Sales Shipment",
        "event_document": event_document,
    }


def make_incoming_tax_invoice(**values):
    """Create and save an Incoming Tax Invoice (an invoice of a supplier registered in ЄРПН, full credit).

    Takes `items` as dicts; the totals are not given by the factory, pass them with the rows.
    """
    from beeone_app.tests.factories import make_tag

    data = {
        "doctype": "Incoming Tax Invoice",
        "posting_date": "2026-11-03",
        "posting_time": "12:00:00",
        "operation_kind": "invoice",
        "supplier_invoice_number": "ПН-" + make_tag(),
        "supplier_invoice_date": "2026-11-03",
        "erpn_reg_number": "91" + make_tag(6, alphabet="0123456789"),
        "erpn_reg_date": "2026-11-03",
        "credit_kind": "full",
        "exchange_rate": 1,
    }
    data.update(values)
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc
