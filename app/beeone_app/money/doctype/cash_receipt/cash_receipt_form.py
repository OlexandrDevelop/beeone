# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Cash Receipt: behaviour of the header — creation, copy, date, kind, organization, cash box, currency, rate (GRO-102);
fields that depend on the kind, totals (GRO-103); choices of the fields and the server checks (GRO-106).

Source: docs/гроші/надходження-в-касу.md (Поведінка полів › Шапка; алгоритми А1, А2, А4).
"""

import frappe

from beeone_app.core import forms
from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create, totals
from beeone_app.money import amounts
from beeone_app.money import operation_kinds

DOCTYPE = "Cash Receipt"
TABLE = "payment_details"
TABLE_KINDS = ("customer_payment", "supplier_refund")

# А4: operation kind -> (constant of BeeOne Settings or None, predefined id of the Cash Flow Item)
CASH_FLOW_ITEMS = {
    "customer_payment": ("cash_flow_item_customer_receipts", "customer_receipts"),
    "supplier_refund": ("cash_flow_item_supplier_payments", "supplier_payments"),
    "advance_holder_return": (None, "advance_holder_return"),
    "from_bank": (None, "transfer"),
    "other": (None, "other_receipts"),
}

# fields that belong to one kind only
KIND_FIELDS = {
    "counterparty": TABLE_KINDS + ("other_settlements",),
    "advance_holder": ("advance_holder_return",),
    "bank_account": ("from_bank",),
    "income_expense_item": ("other",),
    "business_line": ("other",),
}

CONFIRM_DATE = "Перерахувати курси за новою датою?"
CONFIRM_DETAILS = "Розшифровка платежу буде очищена"
CONFIRM_CURRENCY = "Валюта каси інша; суми буде перераховано"
CONFIRM_CONTRACTS = "Договори іншої організації буде очищено"
CONFIRM_COUNTERPARTY = "Розшифровка платежу буде очищена"


# ---------------------------------------------------------------- А4


def default_cash_flow_item(kind):
    """А4: the Cash Flow Item of the operation kind; None when the item does not exist yet."""
    from beeone_app.company.settings import get_setting
    from beeone_app.money.data.cash_flow_items import get_predefined

    constant, predefined_id = CASH_FLOW_ITEMS.get(operation_kinds.base_kind(DOCTYPE, kind) or "", (None, None))
    if not predefined_id:
        return None
    if constant and frappe.get_meta("BeeOne Settings").has_field(constant):
        value = get_setting(constant)
        if value:
            return value
    try:
        return get_predefined(predefined_id)
    except KeyError:
        pass
    # the predefined items are missing (a site installed without them): create them once, idempotently
    from beeone_app.money.install import create_cash_flow_items

    create_cash_flow_items()
    try:
        return get_predefined(predefined_id)
    except KeyError:
        return None


# ---------------------------------------------------------------- А1


def get_rate(currency, date):
    """А1: (rate, multiplicity) of the currency on the date; the accounting currency is 1/1.

    None when the register has no record of the currency on or before the date.
    """
    from beeone_app.company.settings import get_setting

    if not currency or currency == get_setting("accounting_currency"):
        return 1.0, 1
    found = frappe.db.get_value(
        "Currency Rate",
        {"currency": currency, "rate_date": ["<=", str(date)[:10]]},
        ["rate", "multiplicity"],
        order_by="rate_date desc",
    )
    if not found:
        return None
    return float(found[0]), int(found[1] or 1)


def _date(doc):
    return str(doc.get("posting_date") or frappe.utils.today())[:10]


def _apply_rate(doc):
    """Set the rate of the document currency on the document date; a missing rate is reported at save."""
    found = get_rate(doc.get("currency"), _date(doc))
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found


# ---------------------------------------------------------------- А2


def _rows(doc):
    return list(doc.get(TABLE) or [])


def _has_amounts(doc):
    return float(doc.get("document_amount") or 0) > 0 or any(float(row.get("payment_amount") or 0) > 0 for row in _rows(doc))


def _contract_currency(row):
    if not row.get("contract"):
        return None
    return frappe.db.get_value("Counterparty Contract", row.contract, "settlement_currency")


def _same_currency(doc, row):
    contract_currency = _contract_currency(row)
    return not contract_currency or contract_currency == doc.get("currency")


def _row_vat_percent(row):
    """А5: the percent of the VAT rate of the row; exempt and not-object kinds give 0."""
    if not row.get("vat_rate"):
        return 0
    kind, percent = frappe.db.get_value("VAT Rate", row.vat_rate, ["vat_kind", "rate"]) or (None, 0)
    return percent if kind == "taxable" else 0


def _fill_vat_rate(row):
    """The VAT rate of a new row: of the contract / order, else the constant «Основна ставка ПДВ» (the rate of the row is filled on creation)."""
    if not row.get("vat_rate") and row.get("contract"):
        from beeone_app.money.doctype.cash_payment.cash_payment_form import default_vat_rate

        row.vat_rate = default_vat_rate(row)


def _recalculate_vat(row):
    _fill_vat_rate(row)
    row.vat_amount = float(amounts.vat_amount(row.get("payment_amount"), _row_vat_percent(row)))


def _recalculate_row(doc, row, refresh_rate=True):
    """А2, А5: the settlement rate by the contract currency, the settlement amount and the VAT of the row."""
    rate = float(doc.get("exchange_rate") or 1)
    multiplicity = int(doc.get("exchange_multiplicity") or 1)
    payment = float(row.get("payment_amount") or 0)
    contract_currency = _contract_currency(row)
    if not contract_currency or contract_currency == doc.get("currency"):
        row.settlement_rate, row.settlement_multiplicity = rate, multiplicity
        row.settlement_amount = payment
    else:
        if refresh_rate:
            found = get_rate(contract_currency, _date(doc))
            if found:
                row.settlement_rate, row.settlement_multiplicity = found
        if float(row.get("settlement_rate") or 0) > 0:
            row.settlement_amount = float(
                amounts.settlement_amount(
                    payment, rate, multiplicity, row.settlement_rate, row.get("settlement_multiplicity") or 1
                )
            )
    _recalculate_vat(row)
    _settlement_type_by_contract(row)


def _recalculate_rows(doc, refresh_rate=True):
    for row in _rows(doc):
        _recalculate_row(doc, row, refresh_rate)


# ---------------------------------------------------------------- creation and copy


def _user_organization():
    """The organization of the user (User Default), the constant default_organization is the fallback."""
    from beeone_app.company.settings import get_setting

    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    return organization or get_setting("default_organization")


def main_cash_box(organization):
    """The main cash box of the organization, the same rule as Cash Payment: the user's own box when it is of the
    organization, else ``Organization.main_cash_box`` (docs/компанія/організації.md), else the one box."""
    from beeone_app.money.doctype.cash_payment.cash_payment_form import main_cash_box as cash_payment_main_cash_box

    return cash_payment_main_cash_box(organization)


@on_create(DOCTYPE)
def on_create_cash_receipt(doc):
    doc.operation_kind = "customer_payment"
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.document_amount = 0
    doc.organization = _user_organization()
    box = main_cash_box(doc.organization)
    if box:
        doc.cash_box = box
        values = frappe.db.get_value("Cash Box", box, ["currency", "cashier"], as_dict=True)
        doc.currency = values.currency
        doc.cashier = values.cashier
    _apply_rate(doc)
    doc.cash_flow_item = default_cash_flow_item(doc.operation_kind)


@on_copy(DOCTYPE)
def on_copy_cash_receipt(doc, source):
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    _apply_rate(doc)
    _recalculate_rows(doc)


# ---------------------------------------------------------------- date


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    if _has_amounts(doc):
        confirm(CONFIRM_DATE, key="recalculate_rates")
    _apply_rate(doc)
    _recalculate_rows(doc)


# ---------------------------------------------------------------- kind


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    kind = operation_kinds.base_kind(DOCTYPE, doc.get("operation_kind"))
    if _rows(doc):
        confirm(CONFIRM_DETAILS, key="clear_payment_details")
        doc.set(TABLE, [])
    for fieldname, kinds in KIND_FIELDS.items():
        if kind not in kinds:
            doc.set(fieldname, None)
    item = default_cash_flow_item(kind)
    if item:
        doc.cash_flow_item = item
    operation_kinds.apply_defaults(doc)
    if kind in TABLE_KINDS:
        doc.document_amount = sum(float(row.get("payment_amount") or 0) for row in _rows(doc))


# ---------------------------------------------------------------- counterparty


CONTRACT_KINDS = {"customer_payment": "with_customer", "supplier_refund": "with_supplier"}


def _single_contract(doc):
    """The only contract of the counterparty with the organization of the kind of the document, else None."""
    contract_kind = CONTRACT_KINDS.get(doc.get("operation_kind"))
    if not (doc.get("counterparty") and doc.get("organization") and contract_kind):
        return None
    found = frappe.get_all(
        "Counterparty Contract",
        filters={
            "counterparty": doc.counterparty,
            "organization": doc.organization,
            "contract_kind": contract_kind,
            "deletion_mark": 0,
        },
        pluck="name",
        limit=2,
    )
    return found[0] if len(found) == 1 else None


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    if _rows(doc):
        confirm(CONFIRM_COUNTERPARTY, key="clear_payment_details")
        doc.set(TABLE, [])
    counterparty = doc.get("counterparty")
    if not counterparty:
        return
    contract = _single_contract(doc)
    if contract:
        doc.append(TABLE, {"contract": contract})
        _recalculate_rows(doc)
    if not doc.get("accepted_from"):
        name = frappe.db.get_value("Counterparty", counterparty, "counterparty_name")
        if name:
            doc.accepted_from = name


# ---------------------------------------------------------------- advance holder


def advance_holder_debt(doc):
    """The balance of the advance holder by the register «Розрахунки з підзвітними» in the document currency."""
    return float(
        frappe.db.sql(
            """select coalesce(sum(amount_currency), 0) from `tabAdvance Holder Settlements`
            where organization = %s and employee = %s and currency = %s""",
            (doc.get("organization"), doc.get("advance_holder"), doc.get("currency")),
        )[0][0]
        or 0
    )


@on_change(DOCTYPE, "advance_holder")
def on_change_advance_holder(doc, row=None):
    employee = doc.get("advance_holder")
    if not employee:
        return
    doc.accepted_from = frappe.get_doc("Employee", employee)._short_name()
    if float(doc.get("document_amount") or 0) == 0:
        debt = advance_holder_debt(doc)
        if debt > 0:
            doc.document_amount = round(debt, 2)


# ---------------------------------------------------------------- document amount, totals


@on_change(DOCTYPE, "document_amount")
def on_change_document_amount(doc, row=None):
    """A kind with the table: the amount is the sum of the rows; a typed amount makes the only row when there is none."""
    if doc.get("operation_kind") not in TABLE_KINDS or _rows(doc):
        return
    amount = float(doc.get("document_amount") or 0)
    if amount > 0:
        doc.append(TABLE, {"payment_amount": amount, "contract": _single_contract(doc)})
        _recalculate_rows(doc)


@totals(DOCTYPE)
def calculate_totals(doc):
    rows = _rows(doc)
    for row in rows:
        # the VAT of a row is derived (read-only): it always follows the payment amount and the VAT rate
        _recalculate_vat(row)
    doc.total_vat = round(sum(float(row.get("vat_amount") or 0) for row in rows), 2)
    if doc.get("operation_kind") in TABLE_KINDS:
        doc.document_amount = round(sum(float(row.get("payment_amount") or 0) for row in rows), 2)


# ---------------------------------------------------------------- organization


def _foreign_contract_rows(doc):
    return [
        row
        for row in _rows(doc)
        if row.get("contract")
        and frappe.db.get_value("Counterparty Contract", row.contract, "organization") != doc.get("organization")
    ]


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    organization = doc.get("organization")
    box = doc.get("cash_box")
    box_stays = bool(box) and frappe.db.get_value("Cash Box", box, "organization") == organization
    new_box = box if box_stays else main_cash_box(organization)
    new_currency = frappe.db.get_value("Cash Box", new_box, "currency") if new_box else None
    if new_currency and new_currency != doc.get("currency") and _has_amounts(doc):
        confirm(CONFIRM_CURRENCY, key="cash_box_currency")
    foreign = _foreign_contract_rows(doc)
    if foreign:
        confirm(CONFIRM_CONTRACTS, key="clear_foreign_contracts")
        for foreign_row in foreign:
            foreign_row.contract = None
    if doc.get("bank_account") and frappe.db.get_value("Bank Account", doc.bank_account, "owner") != organization:
        doc.bank_account = None
    if not box_stays:
        doc.cash_box = new_box
        if new_box:
            _apply_cash_box(doc)


# ---------------------------------------------------------------- cash box, currency, rate


def _apply_cash_box(doc):
    currency = frappe.db.get_value("Cash Box", doc.cash_box, "currency")
    if currency:
        doc.currency = currency
    _apply_rate(doc)
    _recalculate_rows(doc)


@on_change(DOCTYPE, "cash_box")
def on_change_cash_box(doc, row=None):
    if not doc.get("cash_box"):
        return
    currency = frappe.db.get_value("Cash Box", doc.cash_box, "currency")
    if currency and currency != doc.get("currency") and _has_amounts(doc):
        confirm(CONFIRM_CURRENCY, key="cash_box_currency")
    _apply_cash_box(doc)
    if not doc.get("cashier"):
        cashier = frappe.db.get_value("Cash Box", doc.cash_box, "cashier")
        if cashier:
            doc.cashier = cashier


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    """The currency is read-only: it changes only through the cash box."""
    currency = frappe.db.get_value("Cash Box", doc.cash_box, "currency") if doc.get("cash_box") else None
    if currency:
        doc.currency = currency


def _on_change_rate(doc, row=None):
    from beeone_app.company.settings import get_setting

    if doc.get("currency") and doc.currency == get_setting("accounting_currency"):
        doc.exchange_rate, doc.exchange_multiplicity = 1.0, 1
    _recalculate_rows(doc, refresh_rate=False)


on_change(DOCTYPE, "exchange_rate")(_on_change_rate)
on_change(DOCTYPE, "exchange_multiplicity")(_on_change_rate)


# ---------------------------------------------------------------- table: contract, order, settlement document, invoice (GRO-104)

ORDER_TYPES = {"customer_payment": "Customer Order", "supplier_refund": "Supplier Order"}
INVOICE_TYPES = {"customer_payment": "Sales Invoice for Payment", "supplier_refund": "Supplier Invoice for Payment"}
SETTLEMENT_REGISTERS = {"customer_payment": "Customer Settlements", "supplier_refund": "Supplier Settlements"}
MESSAGE_LINKS_CLEARED = "Договір рядка змінено: замовлення, документ розрахунків і рахунок іншого договору очищено"


def _link_contract(doctype, name):
    """The contract of a linked document, None when the link or the field is missing."""
    if not (doctype and name) or not frappe.db.exists("DocType", doctype):
        return None
    if not frappe.get_meta(doctype).has_field("contract"):
        return None
    return frappe.db.get_value(doctype, name, "contract")


def _link_order(doctype, name):
    """The order of a linked document (customer or supplier order), None when it has none."""
    if not (doctype and name) or not frappe.db.exists("DocType", doctype):
        return None, None
    meta = frappe.get_meta(doctype)
    for fieldname, order_type in (("customer_order", "Customer Order"), ("supplier_order", "Supplier Order")):
        if meta.has_field(fieldname):
            value = frappe.db.get_value(doctype, name, fieldname)
            if value:
                return order_type, value
    return None, None


def order_balance(order):
    """А3: the balance of the plan of the order by «Payment Calendar» (planned minus paid)."""
    return float(
        frappe.db.sql(
            "select coalesce(sum(amount_currency), 0) from `tabPayment Calendar` where planning_document = %s", (order,)
        )[0][0]
        or 0
    )


def settlement_document_debt(doc, document):
    """А3: the debt by the settlement document by the register of the settlements of the document kind."""
    register = SETTLEMENT_REGISTERS.get(doc.get("operation_kind"))
    if not register:
        return 0.0
    return float(
        frappe.db.sql(
            f"""select coalesce(sum(amount_currency), 0) from `tab{register}`
            where settlement_document = %s and settlement_type = 'debt'""",
            (document,),
        )[0][0]
        or 0
    )


def invoice_balance(invoice):
    """А3: what is left to pay by the invoice by «Invoices for Payment Register»."""
    return float(
        frappe.db.sql(
            "select coalesce(sum(amount), 0) from `tabInvoices for Payment Register` where invoice = %s", (invoice,)
        )[0][0]
        or 0
    )


def _fill_amount(doc, row, amount):
    """A typed amount is kept; an empty one gets the balance when it is positive."""
    if float(row.get("payment_amount") or 0) == 0 and amount > 0:
        row.payment_amount = round(amount, 2)


def _fill_contract(row, contract):
    if contract and not row.get("contract"):
        row.contract = contract
        _settlement_type_by_contract(row)


def _settlement_type_by_contract(row):
    if row.get("contract") and frappe.db.get_value("Counterparty Contract", row.contract, "settlement_mode") == "by_contract":
        row.settlement_type = "debt"


@on_change(DOCTYPE, "payment_details.contract")
def on_change_row_contract(doc, row=None):
    if row is None:
        return
    contract = row.get("contract")
    cleared = False
    if contract:
        for link_type, link in (
            ("order_type", "order"),
            ("settlement_document_type", "settlement_document"),
            ("invoice_type", "invoice"),
        ):
            if row.get(link) and _link_contract(row.get(link_type), row.get(link)) not in (None, contract):
                row.set(link, None)
                cleared = True
    if cleared:
        frappe.msgprint(MESSAGE_LINKS_CLEARED)
    _settlement_type_by_contract(row)
    _recalculate_rows(doc)


@on_change(DOCTYPE, "payment_details.order")
def on_change_row_order(doc, row=None):
    if row is None or not row.get("order"):
        return
    kind = doc.get("operation_kind")
    if not row.get("order_type"):
        row.order_type = ORDER_TYPES.get(kind)
    _fill_contract(row, _link_contract(row.order_type, row.order))
    _fill_amount(doc, row, order_balance(row.order))
    _recalculate_rows(doc, refresh_rate=False)


@on_change(DOCTYPE, "payment_details.settlement_document")
def on_change_row_settlement_document(doc, row=None):
    if row is None or not row.get("settlement_document"):
        return
    document_type, document = row.get("settlement_document_type"), row.settlement_document
    _fill_contract(row, _link_contract(document_type, document))
    order_type, order = _link_order(document_type, document)
    if order and not row.get("order"):
        row.order_type, row.order = order_type, order
    _fill_amount(doc, row, settlement_document_debt(doc, document))
    row.settlement_type = "debt"
    _recalculate_rows(doc, refresh_rate=False)


@on_change(DOCTYPE, "payment_details.invoice")
def on_change_row_invoice(doc, row=None):
    if row is None or not row.get("invoice"):
        return
    if not row.get("invoice_type"):
        row.invoice_type = INVOICE_TYPES.get(doc.get("operation_kind"))
    _fill_contract(row, _link_contract(row.invoice_type, row.invoice))
    order_type, order = _link_order(row.invoice_type, row.invoice)
    if order and not row.get("order"):
        row.order_type, row.order = order_type, order
    _fill_amount(doc, row, invoice_balance(row.invoice))
    _recalculate_rows(doc, refresh_rate=False)


# ---------------------------------------------------------------- table: amounts, VAT (GRO-105)


@on_change(DOCTYPE, "payment_details.payment_amount")
def on_change_row_payment_amount(doc, row=None):
    if row is not None:
        _recalculate_row(doc, row, refresh_rate=False)


@on_change(DOCTYPE, "payment_details.settlement_rate")
def on_change_row_settlement_rate(doc, row=None):
    if row is not None:
        _recalculate_row(doc, row, refresh_rate=False)


@on_change(DOCTYPE, "payment_details.settlement_multiplicity")
def on_change_row_settlement_multiplicity(doc, row=None):
    if row is not None:
        _recalculate_row(doc, row, refresh_rate=False)


@on_change(DOCTYPE, "payment_details.settlement_amount")
def on_change_row_settlement_amount(doc, row=None):
    """А2: editable only when the currencies differ (then the rate is found back); else the amount is put back."""
    if row is None:
        return
    if _same_currency(doc, row):
        _recalculate_row(doc, row, refresh_rate=False)
        return
    back = amounts.settlement_rate_back(
        row.get("payment_amount"),
        doc.get("exchange_rate") or 1,
        doc.get("exchange_multiplicity") or 1,
        row.get("settlement_amount"),
        row.get("settlement_multiplicity") or 1,
    )
    if back is not None:
        row.settlement_rate = float(back)


@on_change(DOCTYPE, "payment_details.vat_rate")
def on_change_row_vat_rate(doc, row=None):
    if row is not None:
        _recalculate_vat(row)


@on_change(DOCTYPE, "payment_details.vat_amount")
def on_change_row_vat_amount(doc, row=None):
    """А5: read-only, a typed value is put back."""
    if row is not None:
        _recalculate_vat(row)


@on_change(DOCTYPE, "payment_details.settlement_type")
def on_change_row_settlement_type(doc, row=None):
    """А3: «Борг» only in the mode «за договором»; «Аванс» clears the settlement document."""
    if row is None:
        return
    _settlement_type_by_contract(row)
    if row.get("settlement_type") == "advance":
        row.settlement_document = None


# ---------------------------------------------------------------- choices and server checks (GRO-106)
#
# Every @choice gives the filter of the form. At save the platform applies the same filter with the name of the value,
# which cannot carry the verbatim messages of the document; so the filters answer «no restriction» while a document is
# being saved (_action is set by Frappe only in save/submit) and `check_choices` throws the messages of the document.

CONTRACT_KINDS_BY_KIND = {
    "customer_payment": ("with_customer", "with_commission_agent"),
    "supplier_refund": ("with_supplier", "with_consignor"),
}
COUNTERPARTY_FLAGS = {"customer_payment": "is_customer", "supplier_refund": "is_supplier"}
OPEN_STATE_GROUPS = ("open", "in_progress")


def _saving(doc):
    """True while Frappe saves the document; the filters of the form are not applied then (see above)."""
    return bool(getattr(doc, "_action", None))


def _choice(fieldname):
    """@choice whose filter is empty at save: `check_choices` does the check with the message of the document."""

    def decorator(fn):
        def wrapper(doc, row=None):
            return {} if _saving(doc) else fn(doc, row)

        wrapper.__name__ = fn.__name__
        choice(DOCTYPE, fieldname, allow_groups=fieldname == "counterparty")(wrapper)
        return fn

    return decorator


def _allowed_organizations():
    """The organizations the session user may use (RLS, User Permission); None when the user is not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    return [entry.get("doc") for entry in entries] if entries else None


def _short_name(employee):
    try:
        return frappe.get_doc("Employee", employee)._short_name()
    except Exception:
        return employee


def _title(doctype, name, field):
    return frappe.db.get_value(doctype, name, field) or name


def _employees_at(organization, date=None):
    rows = frappe.get_all(
        "Employee", filters={"organization": organization or "", "deletion_mark": 0}, fields=["name", "dismissal_date"]
    )
    day = frappe.utils.getdate(date) if date else None
    return [r.name for r in rows if not (day and r.dismissal_date and frappe.utils.getdate(r.dismissal_date) < day)]


def _kind_option_enabled(kind):
    from beeone_app.company.settings import get_setting

    return kind != "advance_holder_return" or bool(get_setting("use_advance_holders"))


@_choice("organization")
def organization_choice(doc, row=None):
    allowed = _allowed_organizations()
    return {} if allowed is None else {"name": ["in", allowed or [""]]}


@_choice("cash_box")
def cash_box_choice(doc, row=None):
    return {"organization": doc.get("organization") or "", "deletion_mark": 0}


@_choice("currency")
def currency_choice(doc, row=None):
    currency = frappe.db.get_value("Cash Box", doc.get("cash_box"), "currency") if doc.get("cash_box") else None
    return {"name": currency} if currency else {}


@_choice("counterparty")
def counterparty_choice(doc, row=None):
    filters = {"is_group": 0, "deletion_mark": 0}
    flag = COUNTERPARTY_FLAGS.get(doc.get("operation_kind"))
    if flag:
        filters[flag] = 1
    return filters


@_choice("advance_holder")
def advance_holder_choice(doc, row=None):
    return {"name": ["in", _employees_at(doc.get("organization"), _date(doc)) or [""]]}


@_choice("cashier")
def cashier_choice(doc, row=None):
    return {"organization": doc.get("organization") or "", "deletion_mark": 0}


@_choice("bank_account")
def bank_account_choice(doc, row=None):
    filters = {"owner": doc.get("organization") or "", "is_closed": 0, "deletion_mark": 0}
    if doc.get("currency"):
        filters["currency"] = doc.currency
    return filters


@_choice("cash_flow_item")
def cash_flow_item_choice(doc, row=None):
    filters = {"direction": ["!=", "payment"], "is_group": 0, "deletion_mark": 0}
    if doc.get("operation_kind") != "from_bank":
        filters["predefined_id"] = ["!=", "transfer"]
    return filters


@_choice("income_expense_item")
def income_expense_item_choice(doc, row=None):
    return {"item_kind": "income", "is_group": 0, "deletion_mark": 0}


@_choice("business_line")
def business_line_choice(doc, row=None):
    return {"deletion_mark": 0}


def _row_order_type(doc, row):
    return (row.get("order_type") if row else None) or ORDER_TYPES.get(doc.get("operation_kind"))


def _row_scope(doc, row, doctype):
    """The filters of counterparty and contract of the row for the linked documents that have such fields."""
    filters = {"docstatus": 1}
    meta = frappe.get_meta(doctype)
    if doc.get("counterparty") and meta.has_field("counterparty"):
        filters["counterparty"] = doc.counterparty
    if row and row.get("contract") and meta.has_field("contract"):
        filters["contract"] = row.contract
    return filters


@_choice("payment_details.contract")
def row_contract_choice(doc, row=None):
    kinds = CONTRACT_KINDS_BY_KIND.get(doc.get("operation_kind"))
    filters = {
        "counterparty": doc.get("counterparty") or "",
        "organization": doc.get("organization") or "",
        "deletion_mark": 0,
    }
    if kinds:
        filters["contract_kind"] = ["in", list(kinds)]
    return filters


@_choice("payment_details.order")
def row_order_choice(doc, row=None):
    doctype = _row_order_type(doc, row)
    if not doctype:
        return {}
    filters = _row_scope(doc, row, doctype)
    states = frappe.get_all(
        doctype.replace("Order", "Order State"), filters={"state_group": ["in", list(OPEN_STATE_GROUPS)]}, pluck="name"
    )
    filters["order_state"] = ["in", states or [""]]
    return filters


def _settlement_document_names(doc, doctype):
    register = SETTLEMENT_REGISTERS.get(doc.get("operation_kind"))
    if not register:
        return []
    rows = frappe.db.sql(
        f"""select settlement_document from `tab{register}` where settlement_document_type = %s
        and settlement_type = 'debt' group by settlement_document having abs(sum(amount_currency)) > 0.005""",
        (doctype,),
    )
    return [r[0] for r in rows]


@_choice("payment_details.settlement_document")
def row_settlement_document_choice(doc, row=None):
    doctype = row.get("settlement_document_type") if row else None
    if not doctype:
        return {"docstatus": 1}
    filters = _row_scope(doc, row, doctype)
    filters["name"] = ["in", _settlement_document_names(doc, doctype) or [""]]
    return filters


@_choice("payment_details.invoice")
def row_invoice_choice(doc, row=None):
    doctype = (row.get("invoice_type") if row else None) or INVOICE_TYPES.get(doc.get("operation_kind"))
    if not doctype:
        return {}
    filters = _row_scope(doc, row, doctype)
    unpaid = frappe.db.sql(
        "select invoice from `tabInvoices for Payment Register` group by invoice having sum(amount) > 0.005"
    )
    filters["name"] = ["in", [r[0] for r in unpaid] or [""]]
    return filters


@_choice("payment_details.vat_rate")
def row_vat_rate_choice(doc, row=None):
    return {"disabled": 0}


# ---------------------------------------------------------------- server checks


def _check_header(doc):
    kind = doc.get("operation_kind")
    if not _kind_option_enabled(kind):
        frappe.throw("Вид операції „Від підзвітної особи“ недоступний: облік підзвітних осіб не ввімкнено")
    organization = doc.get("organization")
    allowed = _allowed_organizations()
    if organization and allowed is not None and organization not in allowed:
        frappe.throw("Немає доступу до організації", frappe.PermissionError)
    box = None
    if doc.get("cash_box"):
        box = frappe.db.get_value("Cash Box", doc.cash_box, ["organization", "currency"], as_dict=True)
        if box and box.organization != organization:
            frappe.throw(f"Каса „{doc.cash_box}“ не належить організації „{organization}“")
    if box and doc.get("currency") and doc.currency != box.currency:
        frappe.throw("Валюта документа має збігатися з валютою каси")
    _check_counterparty(doc)
    _check_advance_holder(doc)
    _check_cashier(doc)
    _check_bank_account(doc, box)
    _check_items(doc)


def _check_counterparty(doc):
    counterparty = doc.get("counterparty")
    if not counterparty:
        return
    values = frappe.db.get_value("Counterparty", counterparty, ["is_group", "is_customer", "is_supplier"], as_dict=True)
    if not values:
        return
    if values.is_group:
        frappe.throw(f"Контрагент „{counterparty}“ — група, вибрати можна лише елемент")
    flag = COUNTERPARTY_FLAGS.get(doc.get("operation_kind"))
    if flag and not values.get(flag):
        frappe.throw("Контрагент не є покупцем/постачальником")


def _check_advance_holder(doc):
    employee = doc.get("advance_holder")
    if employee and employee not in _employees_at(doc.get("organization"), _date(doc)):
        frappe.throw(f"Співробітник „{_short_name(employee)}“ не працює в організації на дату документа")


def _check_cashier(doc):
    cashier = doc.get("cashier")
    if cashier and frappe.db.get_value("Employee", cashier, "organization") != doc.get("organization"):
        frappe.throw("Касир не працює в організації")


def _check_bank_account(doc, box):
    account = doc.get("bank_account")
    if not account:
        return
    values = frappe.db.get_value("Bank Account", account, ["owner", "is_closed", "currency"], as_dict=True)
    if not values:
        return
    if values.owner != doc.get("organization") or values.is_closed:
        frappe.throw("Рахунок не належить організації або закритий")
    if box and values.currency != box.currency:
        frappe.throw("Валюта рахунку має збігатися з валютою каси")


def _check_items(doc):
    item = doc.get("cash_flow_item")
    if item:
        direction, predefined_id, title = frappe.db.get_value(
            "Cash Flow Item", item, ["direction", "predefined_id", "title"]
        ) or (None, None, item)
        # the А4 item of the kind is always allowed: supplier_refund is supplier_payments with the reverse sign
        if direction == "payment" and item != default_cash_flow_item(doc.get("operation_kind")):
            frappe.throw(f"Стаття „{title or item}“ призначена для виплат")
        if predefined_id == "transfer" and doc.get("operation_kind") != "from_bank":
            frappe.throw(f"Стаття „{title or item}“ службова і недоступна для вибору")
    income = doc.get("income_expense_item")
    if income:
        item_kind, title = frappe.db.get_value("Income Expense Item", income, ["item_kind", "title"]) or (None, income)
        if item_kind != "income":
            frappe.throw(f"Стаття „{title or income}“ не є статтею доходів")


def _check_rows(doc):
    if doc.get("operation_kind") not in TABLE_KINDS:
        return
    kinds = CONTRACT_KINDS_BY_KIND[doc.operation_kind]
    for row in _rows(doc):
        _check_row_contract(doc, row, kinds)
        _check_row_order(doc, row)
        _check_row_settlement_document(doc, row)
        _check_row_invoice(doc, row)
        if row.get("vat_rate") and frappe.db.get_value("VAT Rate", row.vat_rate, "disabled"):
            frappe.throw(f"Ставку ПДВ „{_title('VAT Rate', row.vat_rate, 'vat_name')}“ вимкнено")


def _check_row_contract(doc, row, kinds):
    if not row.get("contract"):
        return
    values = frappe.db.get_value(
        "Counterparty Contract", row.contract, ["counterparty", "organization", "contract_kind"], as_dict=True
    )
    if (
        values
        and values.counterparty == doc.get("counterparty")
        and values.organization == doc.get("organization")
        and values.contract_kind in kinds
    ):
        return
    frappe.throw(f"Договір „{row.contract}“ не належить контрагенту / організації / виду операції")


def _belongs(doc, row, doctype, name):
    """The linked document has the counterparty and the contract of the row (when it has such fields)."""
    if not (doctype and frappe.db.exists("DocType", doctype)):
        return True
    meta = frappe.get_meta(doctype)
    values = frappe.db.get_value(doctype, name, [f for f in ("counterparty", "contract") if meta.has_field(f)], as_dict=True)
    if not values:
        return False
    if values.get("counterparty") and doc.get("counterparty") and values.counterparty != doc.counterparty:
        return False
    return not (values.get("contract") and row.get("contract") and values.contract != row.contract)


def _check_row_order(doc, row):
    order = row.get("order")
    if not order:
        return
    doctype = _row_order_type(doc, row)
    values = frappe.db.get_value(doctype, order, ["docstatus", "order_state"], as_dict=True) if doctype else None
    group = (
        frappe.db.get_value(doctype.replace("Order", "Order State"), values.order_state, "state_group") if values else None
    )
    if not values or values.docstatus != 1 or group not in OPEN_STATE_GROUPS or not _belongs(doc, row, doctype, order):
        frappe.throw(f"Замовлення „{order}“ не належить договору / стан завершено")


def _check_row_settlement_document(doc, row):
    document = row.get("settlement_document")
    if not document:
        return
    doctype = row.get("settlement_document_type")
    debt = settlement_document_debt(doc, document)
    # a refund of the supplier reduces his (negative) debt, so the balance of its register may be below zero
    has_debt = debt > 0.005 if doc.operation_kind == "customer_payment" else abs(debt) > 0.005
    if not has_debt or not _belongs(doc, row, doctype, document):
        frappe.throw(f"Документ розрахунків „{document}“ не належить договору або не має боргу")


def _check_row_invoice(doc, row):
    invoice = row.get("invoice")
    if not invoice:
        return
    doctype = row.get("invoice_type") or INVOICE_TYPES.get(doc.get("operation_kind"))
    docstatus = frappe.db.get_value(doctype, invoice, "docstatus") if doctype else None
    if docstatus != 1 or invoice_balance(invoice) <= 0.005 or not _belongs(doc, row, doctype, invoice):
        frappe.throw(f"Рахунок „{invoice}“ не належить контрагенту / вже оплачений")


@totals(DOCTYPE)
def check_choices(doc):
    """The server checks of the choices; they run at save only, not when the form recalculates the totals."""
    if getattr(doc, "_action", None) in (None, "cancel"):
        return
    _check_header(doc)
    _check_rows(doc)


# ---------------------------------------------------------------- commands: fill by debt, pick documents (GRO-119)
#
# Source: docs/гроші/надходження-в-касу.md (Форми › команди; А3). The debt is the balance «Борг» of the register of the
# settlements of the kind (Customer / Supplier Settlements) of the counterparty in the organization; the oldest first.

MESSAGE_NO_COUNTERPARTY = "Не заповнено поле „Контрагент“"
MESSAGE_NO_ORGANIZATION = "Не заповнено поле „Організація“"
MESSAGE_NOT_TABLE_KIND = "Команда доступна лише для видів «Оплата від покупця» і «Повернення від постачальника»"
EPSILON = 0.005


def _command_doc(doc):
    """The document of the command: a Document, or a dict / JSON of the form."""
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    if isinstance(doc, dict):
        doc = frappe.get_doc(doc)
    frappe.has_permission(DOCTYPE, "read", throw=True)
    return doc


def _check_command(doc):
    if doc.get("operation_kind") not in TABLE_KINDS:
        frappe.throw(MESSAGE_NOT_TABLE_KIND)
    if not doc.get("counterparty"):
        frappe.throw(MESSAGE_NO_COUNTERPARTY)
    if not doc.get("organization"):
        frappe.throw(MESSAGE_NO_ORGANIZATION)


def _to_document_currency(doc, contract, amount):
    """The amount in the settlement currency of the contract -> the currency of the document (А2)."""
    currency = frappe.db.get_value("Counterparty Contract", contract, "settlement_currency")
    if not currency or currency == doc.get("currency"):
        return float(amount)
    found = get_rate(currency, _date(doc))
    if not found:
        frappe.throw(f"Не задано курс валюти {currency} на {_date(doc)}")
    rate, multiplicity = float(doc.get("exchange_rate") or 1), int(doc.get("exchange_multiplicity") or 1)
    return float(amount) * (found[0] / found[1]) / (rate / multiplicity)


def _open_debts(doc):
    """А3: open debts of the counterparty, the oldest first.

    «За розрахунковими документами» contract: one entry per settlement document; «за договором»: one per contract.
    Only posted documents with the balance «Борг» > 0.
    """
    register = SETTLEMENT_REGISTERS[doc.operation_kind]
    order_field = "customer_order" if register == "Customer Settlements" else "supplier_order"
    records = frappe.db.sql(
        f"""select contract, settlement_document_type, settlement_document, max({order_field}) as `order`,
            sum(amount_currency) as debt, min(concat(posting_date, ' ', coalesce(posting_time, '00:00:00'))) as since
        from `tab{register}` where organization = %s and counterparty = %s and settlement_type = 'debt'
        group by contract, settlement_document_type, settlement_document
        having sum(amount_currency) > {EPSILON}
        order by since, contract, settlement_document""",
        (doc.organization, doc.counterparty),
        as_dict=True,
    )
    modes = {}
    by_contract = {}
    result = []
    for record in records:
        mode = modes.setdefault(
            record.contract, frappe.db.get_value("Counterparty Contract", record.contract, "settlement_mode")
        )
        if mode == "by_contract":
            entry = by_contract.get(record.contract)
            if entry is None:
                entry = by_contract[record.contract] = {
                    "contract": record.contract,
                    "settlement_document_type": None,
                    "settlement_document": None,
                    "order": None,
                    "debt": 0.0,
                    "since": record.since,
                }
                result.append(entry)
            entry["debt"] += float(record.debt)
            continue
        if record.settlement_document and not _is_posted(record.settlement_document_type, record.settlement_document):
            continue
        result.append({**record, "debt": float(record.debt)})
    result.sort(key=lambda entry: str(entry["since"]))
    return result


def _is_posted(doctype, name):
    if not (doctype and frappe.db.exists("DocType", doctype)):
        return True
    return frappe.db.get_value(doctype, name, "docstatus") == 1


def _add_debt_row(doc, entry, amount):
    row = doc.append(
        TABLE,
        {
            "contract": entry["contract"],
            "settlement_document_type": entry.get("settlement_document_type"),
            "settlement_document": entry.get("settlement_document"),
            "settlement_type": "debt",
            "payment_amount": round(amount, 2),
        },
    )
    if entry.get("order"):
        row.order_type = ORDER_TYPES.get(doc.operation_kind)
        row.order = entry["order"]
    return row


def _finish_command(doc):
    _recalculate_rows(doc)
    calculate_totals(doc)
    return doc.as_dict()


@frappe.whitelist()
def fill_by_debt(doc, confirmed=None):
    """«Заповнити за боргом»: the payment details from the open debts of the counterparty, the oldest first.

    A typed document amount limits the sum of the rows; without it all the debt is taken.
    """
    doc = _command_doc(doc)
    _check_command(doc)
    confirmed = frappe.parse_json(confirmed) if isinstance(confirmed, str) else (confirmed or [])
    old = forms._CONFIRMED_CONTEXT
    forms._CONFIRMED_CONTEXT = confirmed
    try:
        if _rows(doc):
            confirm(CONFIRM_DETAILS, key="clear_payment_details")
    finally:
        forms._CONFIRMED_CONTEXT = old
    limit = float(doc.get("document_amount") or 0)
    doc.set(TABLE, [])
    left = limit if limit > 0 else None
    for entry in _open_debts(doc):
        amount = _to_document_currency(doc, entry["contract"], entry["debt"])
        if left is not None:
            if left <= EPSILON:
                break
            amount = min(amount, left)
            left -= amount
        _add_debt_row(doc, entry, amount)
    return _finish_command(doc)


@frappe.whitelist()
def pick_settlement_documents(doc, selected=None):
    """«Підбір документів розрахунків».

    Without `selected`: the open debts of the counterparty (posted documents with «Борг» > 0) with the balances.
    With `selected` (a list of settlement document names, or of {settlement_document, contract}): adds a row per
    document with the sum of its debt; the rows already in the table are kept.
    """
    doc = _command_doc(doc)
    _check_command(doc)
    debts = [entry for entry in _open_debts(doc) if entry["settlement_document"]]
    for entry in debts:
        entry["debt"] = round(_to_document_currency(doc, entry["contract"], entry["debt"]), 2)
    if selected is None:
        return [
            {
                "contract": entry["contract"],
                "settlement_document_type": entry["settlement_document_type"],
                "settlement_document": entry["settlement_document"],
                "debt": entry["debt"],
                "date": str(entry["since"])[:10],
            }
            for entry in debts
        ]
    selected = frappe.parse_json(selected) if isinstance(selected, str) else selected
    names = {item.get("settlement_document") if isinstance(item, dict) else item for item in selected}
    taken = {row.get("settlement_document") for row in _rows(doc)}
    for entry in debts:
        if entry["settlement_document"] in names and entry["settlement_document"] not in taken:
            _add_debt_row(doc, entry, entry["debt"])
    return _finish_command(doc)


# GRO-337: kind «Інші розрахунки з контрагентами» (ledger_account, other_contract)
from beeone_app.money import settlement_account  # noqa: E402

settlement_account.register(DOCTYPE)
