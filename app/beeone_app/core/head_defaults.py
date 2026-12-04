# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Price requisites of the document head, filled from the organization, the counterparty and the contract (T-2309).

The requisites (currency, rate, multiplicity, price type, discount type, VAT taxation, «Ціна включає ПДВ») are shown in the
dialog «Ціни і валюта» (docs/05-платформа.md, «Шапка документа»), so the user does not edit them one by one: they follow
the organization, the counterparty and the contract. Documents with their own detailed rules (Customer Order, Service Act,
Purchase Receipt ...) have them in their *_form.py; this module gives the same chain to the documents that had none:
organization / counterparty → the main contract (of the kind) → its settlement currency, price type, discount type;
the rate on the date of the document; the VAT taxation by the accounting policy of the organization.
"""

import frappe

from beeone_app.core.forms import on_change

# DocType -> the kind of the contract the counterparty is chosen with (None: any kind)
DOCUMENTS = {
    "Tax Invoice": "with_customer",
    "Incoming Tax Invoice": "with_supplier",
    "Tax Invoice Adjustment": None,
    "POS Return": "with_customer",
    "Retail Sales Report Doc": "with_customer",
    "Supplier Return": "with_supplier",
    "Supplier Invoice for Payment": "with_supplier",
    "Landed Cost": "with_supplier",
    "Consignor Report": "with_consignor",
    "Commission Agent Report": "with_commission_agent",
}


def _get(doc, field):
    return doc.get(field) if hasattr(doc, "get") else getattr(doc, field, None)


def _set(doc, field, value):
    """Set the field if the document has it."""
    if hasattr(doc, "meta"):
        has = doc.meta.has_field(field)
    else:
        has = field in doc if isinstance(doc, dict) else hasattr(doc, field)
    if has or isinstance(doc, dict):
        if hasattr(doc, "set") and callable(doc.set):
            doc.set(field, value)
        elif isinstance(doc, dict):
            doc[field] = value
        else:
            setattr(doc, field, value)


def _date(doc) -> str:
    return str(_get(doc, "posting_date") or frappe.utils.today())[:10]


def main_contract(doc, kind):
    """The contract of the counterparty with the organization (of the kind): the first not marked for deletion."""
    counterparty = _get(doc, "counterparty")
    if not counterparty:
        return None
    filters = {"counterparty": counterparty, "deletion_mark": 0}
    if _get(doc, "organization"):
        filters["organization"] = _get(doc, "organization")
    if kind:
        filters["contract_kind"] = kind
    if frappe.get_meta("Counterparty").has_field("main_contract"):
        main = frappe.db.get_value("Counterparty", counterparty, "main_contract")
        if main and frappe.db.exists("Counterparty Contract", {**filters, "name": main}):
            return main
    found = frappe.get_all("Counterparty Contract", filters=filters, pluck="name", order_by="creation asc", limit=1)
    return found[0] if found else None


def read_rate(doc):
    """The rate and the multiplicity of the currency on the date of the document (the amounts stay)."""
    from beeone_app.sales.doctype.customer_order import pricing

    currency = _get(doc, "currency")
    if not currency:
        return
    rate, multiplicity = pricing._currency_rate(currency, _date(doc))
    _set(doc, "exchange_rate", float(rate))
    _set(doc, "exchange_multiplicity", int(multiplicity))


def policy_taxation(doc):
    """`vat_taxation` by the accounting policy of the organization on the date of the document; None without a policy."""
    organization = _get(doc, "organization")
    if not organization:
        return None
    vat_payer = frappe.db.get_value(
        "Accounting Policy",
        {"organization": organization, "valid_from": ["<=", _date(doc)]},
        "vat_payer",
        order_by="valid_from desc",
    )
    if vat_payer is None:
        return None
    return "taxable" if vat_payer else "not_taxable"


def fill_from_contract(doc):
    contract = _get(doc, "contract")
    if not contract:
        return
    meta = frappe.get_meta("Counterparty Contract")
    fields = [f for f in ("settlement_currency", "price_type", "counterparty_price_type", "discount_type") if meta.has_field(f)]
    values = frappe.db.get_value("Counterparty Contract", contract, fields, as_dict=True) or {}
    if values.get("settlement_currency"):
        _set(doc, "currency", values["settlement_currency"])
        read_rate(doc)
    for field in ("price_type", "counterparty_price_type", "discount_type"):
        if values.get(field):
            _set(doc, field, values[field])
    price_type = _get(doc, "price_type")
    if price_type:
        _set(doc, "amount_includes_vat", 1 if frappe.db.get_value("Price Type", price_type, "amount_includes_vat") else 0)


def fill_taxation(doc):
    taxation = policy_taxation(doc)
    if taxation:
        _set(doc, "vat_taxation", taxation)


def _register(doctype, kind):
    @on_change(doctype, "organization")
    def on_organization(doc, row=None):
        contract = _get(doc, "contract")
        if contract and frappe.db.get_value("Counterparty Contract", contract, "organization") != _get(doc, "organization"):
            _set(doc, "contract", main_contract(doc, kind))
        fill_from_contract(doc)
        fill_taxation(doc)

    @on_change(doctype, "counterparty")
    def on_counterparty(doc, row=None):
        _set(doc, "contract", main_contract(doc, kind))
        fill_from_contract(doc)

    @on_change(doctype, "contract")
    def on_contract(doc, row=None):
        fill_from_contract(doc)

    @on_change(doctype, "posting_date")
    def on_posting_date(doc, row=None):
        read_rate(doc)
        fill_taxation(doc)


for _doctype, _kind in DOCUMENTS.items():
    _register(_doctype, _kind)
