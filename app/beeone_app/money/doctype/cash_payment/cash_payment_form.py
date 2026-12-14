# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Cash Payment: behaviour of the header — creation, copy, date, kind, organization, cash box, currency, rate (GRO-120),
counterparty, advance holder, payroll sheet, bank account, items, budget charge, amounts, text fields (GRO-121);
choices of the header fields (GRO-122).

Source: docs/гроші/видаток-з-каси.md (Поведінка полів › Шапка; алгоритми А1, А2, А4).
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create, totals
from beeone_app.money import amounts

DOCTYPE = "Cash Payment"
TABLE = "payment_details"
TABLE_KINDS = ("supplier_payment", "customer_refund")

# А4: operation kind -> (constant of BeeOne Settings or None, predefined id of the Cash Flow Item)
CASH_FLOW_ITEMS = {
    "supplier_payment": ("cash_flow_item_supplier_payments", "supplier_payments"),
    "customer_refund": (None, "customer_refunds"),
    "payroll": (None, "payroll"),
    "advance_issue": (None, "advance_holder_issue"),
    "to_bank": (None, "transfer"),
    "other": (None, "other_payments"),
}

# fields that belong to one kind only
KIND_FIELDS = {
    "counterparty": TABLE_KINDS + ("other_settlements",),
    "advance_holder": ("advance_issue",),
    "payroll_sheet": ("payroll",),
    "bank_account": ("to_bank",),
    "income_expense_item": ("other",),
    "business_line": ("other",),
    "charge_kind": ("other",),
    "tax_period": ("other",),
}

CONFIRM_DATE = "Перерахувати курси?"
CONFIRM_DETAILS = "Розшифровка платежу буде очищена"
CONFIRM_CURRENCY = "Валюта каси інша; суми буде перераховано"
CONFIRM_CONTRACTS = "Договори іншої організації буде очищено"

CONTRACT_KINDS = {"supplier_payment": "with_supplier", "customer_refund": "with_customer"}
ISSUED_BY_SHEET = "згідно з відомістю"


# ---------------------------------------------------------------- А4


def default_cash_flow_item(kind):
    """А4: the Cash Flow Item of the operation kind; None when the item does not exist yet."""
    from beeone_app.company.settings import get_setting
    from beeone_app.money.data.cash_flow_items import get_predefined

    constant, predefined_id = CASH_FLOW_ITEMS.get(kind or "", (None, None))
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


def _fill_vat_rate(doc, row):
    """The VAT rate of a new row: of the contract / order, else the constant «Основна ставка ПДВ» (docs/гроші/надходження-в-касу.md,
    «Ставка ПДВ»: the rate is required only of a VAT payer, but it is filled for every row); only when the row has none."""
    if row.get("vat_rate"):
        return
    row.vat_rate = default_vat_rate(row, doc)


def _recalculate_vat(row):
    if not row.get("vat_rate") and row.get("contract"):
        row.vat_rate = default_vat_rate(row)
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
    settlement_type_by_contract(row)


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
    """The main cash box of the organization: the user's own box when it is of the organization, else
    ``Organization.main_cash_box`` (docs/компанія/організації.md), else the one box."""
    if not organization:
        return None
    boxes = frappe.get_all("Cash Box", filters={"organization": organization, "deletion_mark": 0}, pluck="name")
    own = frappe.db.get_value("User Default", {"user": frappe.session.user}, "cash_box")
    if own in boxes:
        return own
    main = frappe.db.get_value("Organization", organization, "main_cash_box")
    if main in boxes:
        return main
    return boxes[0] if len(boxes) == 1 else None


@on_create(DOCTYPE)
def on_create_cash_payment(doc):
    doc.operation_kind = "supplier_payment"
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
    # GRO-121: defaults of the kind-specific fields; they are cleared when the kind does not use them
    doc.bank_account = main_bank_account(doc.organization)
    doc.business_line = main_business_line()


@on_copy(DOCTYPE)
def on_copy_cash_payment(doc, source):
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.id_document = None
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
    kind = doc.get("operation_kind")
    if _rows(doc):
        confirm(CONFIRM_DETAILS, key="clear_payment_details")
        doc.set(TABLE, [])
    for fieldname, kinds in KIND_FIELDS.items():
        if kind not in kinds:
            doc.set(fieldname, None)
    item = default_cash_flow_item(kind)
    if item:
        doc.cash_flow_item = item
    if kind == "to_bank" and not doc.get("bank_account"):
        doc.bank_account = main_bank_account(doc.get("organization"))
    if kind == "other" and not doc.get("business_line"):
        doc.business_line = main_business_line()
    if kind in TABLE_KINDS:
        doc.document_amount = round(sum(float(row.get("payment_amount") or 0) for row in _rows(doc)), 2)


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
    if doc.get("payroll_sheet") and frappe.db.get_value("Payroll Statement", doc.payroll_sheet, "organization") != organization:
        doc.payroll_sheet = None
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


# ---------------------------------------------------------------- GRO-121: parties


def main_bank_account(organization):
    """The user's own account when it is an open account of the organization, else the only open account."""
    if not organization:
        return None
    accounts = frappe.get_all(
        "Bank Account", filters={"owner": organization, "is_closed": 0, "deletion_mark": 0}, pluck="name"
    )
    own = frappe.db.get_value("User Default", {"user": frappe.session.user}, "bank_account")
    if own in accounts:
        return own
    return accounts[0] if len(accounts) == 1 else None


def main_business_line():
    """The main business line: the setting when BeeOne Settings has it, otherwise the oldest live line."""
    from beeone_app.company.settings import DOCTYPE as SETTINGS

    if frappe.get_meta(SETTINGS).has_field("default_business_line"):
        from beeone_app.company.settings import get_setting

        value = get_setting("default_business_line")
        if value:
            return value
    lines = frappe.get_all(
        "Business Line", filters={"deletion_mark": 0}, pluck="name", order_by="creation asc", limit_page_length=1
    )
    return lines[0] if lines else None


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
    counterparty = doc.get("counterparty")
    for detail in _rows(doc):
        if detail.get("contract") and frappe.db.get_value("Counterparty Contract", detail.contract, "counterparty") != counterparty:
            detail.contract = None
    if not counterparty:
        return
    contract = _single_contract(doc)
    if contract:
        filled = False
        if not _rows(doc) and doc.get("operation_kind") in TABLE_KINDS:
            # the only contract goes to the first row of the table (docs/гроші/видаток-з-каси.md, «При зміні» контрагента)
            doc.append(TABLE, {"contract": contract})
            filled = True
        for detail in _rows(doc):
            if not detail.get("contract"):
                detail.contract = contract
                filled = True
        if filled:
            _recalculate_rows(doc)
    name = frappe.db.get_value("Counterparty", counterparty, "counterparty_name")
    if name:
        doc.issued_to = name


def _employee_full_name(employee):
    individual = frappe.db.get_value("Employee", employee, "individual")
    full_name = frappe.db.get_value("Individual", individual, "full_name") if individual else None
    return full_name or frappe.db.get_value("Employee", employee, "title") or employee


def advance_holder_debt(doc):
    """The balance of the advance holder by the register «Розрахунки з підзвітними» in the document currency."""
    from beeone_app.core import balances

    rows = balances.current_balance(
        "Advance Holder Settlements",
        filters={"organization": doc.get("organization"), "employee": doc.get("advance_holder"), "currency": doc.get("currency")},
        resources=["amount_currency"],
    )
    return round(sum(float(r.get("amount_currency") or 0) for r in rows or []), 2)


@on_change(DOCTYPE, "advance_holder")
def on_change_advance_holder(doc, row=None):
    employee = doc.get("advance_holder")
    if not employee:
        return
    full_name = _employee_full_name(employee)
    doc.issued_to = full_name
    debt = advance_holder_debt(doc)
    if debt > 0:
        frappe.msgprint(f"У {full_name} є не підтверджений аванс {debt:.2f}", indicator="orange", alert=True)


@on_change(DOCTYPE, "payroll_sheet")
def on_change_payroll_sheet(doc, row=None):
    sheet = doc.get("payroll_sheet")
    if not sheet:
        return
    total, paid = frappe.db.get_value("Payroll Statement", sheet, ["total_amount", "paid_amount"]) or (0, 0)
    doc.document_amount = round(float(total or 0) - float(paid or 0), 2)
    doc.issued_to = ISSUED_BY_SHEET


# ---------------------------------------------------------------- GRO-121: budget charge


def _previous_month_start(doc):
    first = frappe.utils.get_first_day(_date(doc))
    return frappe.utils.add_months(first, -1)


@on_change(DOCTYPE, "charge_kind")
def on_change_charge_kind(doc, row=None):
    kind = doc.get("charge_kind")
    if doc.get("operation_kind") != "other" or not kind:
        doc.charge_kind = None
        doc.tax_period = None
        return
    doc.tax_period = _previous_month_start(doc)
    if kind == "ssc_self":
        name = frappe.db.get_value("Income Expense Item", {"predefined_id": "social_contributions"}, "name")
        if name:
            doc.income_expense_item = name


@on_change(DOCTYPE, "tax_period")
def on_change_tax_period(doc, row=None):
    if doc.get("operation_kind") != "other":
        doc.tax_period = None
    elif doc.get("tax_period"):
        doc.tax_period = frappe.utils.get_first_day(doc.tax_period)


# ---------------------------------------------------------------- GRO-121: amount


def cash_box_balance(doc):
    """The balance of the cash box by the register «Грошові кошти» in the document currency."""
    from beeone_app.core import balances

    rows = balances.current_balance(
        "Cash Balance",
        filters={
            "organization": doc.get("organization"),
            "cash_kind": "cash",
            "cash_account": doc.get("cash_box"),
            "currency": doc.get("currency"),
        },
        resources=["amount_currency"],
    )
    return round(sum(float(r.get("amount_currency") or 0) for r in rows or []), 2)


@on_change(DOCTYPE, "document_amount")
def on_change_document_amount(doc, row=None):
    """A kind with the table: the amount is the sum of the rows (GRO-124); others check the cash box balance."""
    if doc.get("operation_kind") in TABLE_KINDS or not doc.get("cash_box"):
        return
    amount = float(doc.get("document_amount") or 0)
    balance = cash_box_balance(doc)
    if amount > balance:
        frappe.msgprint(
            f"У касі „{doc.cash_box}“ залишок {balance:.2f} — менше за суму документа", indicator="orange", alert=True
        )


@totals(DOCTYPE)
def calculate_totals(doc):
    """А5: the VAT of a row follows its amount and rate; `document_amount` = Σ payment_amount for the kinds with the table."""
    rows = _rows(doc)
    for row in rows:
        _recalculate_vat(row)
    doc.total_vat = round(sum(float(row.get("vat_amount") or 0) for row in rows), 2)
    if doc.get("operation_kind") in TABLE_KINDS:
        doc.document_amount = round(sum(float(row.get("payment_amount") or 0) for row in rows), 2)


# ---------------------------------------------------------------- GRO-123: table — contract, order, settlement document, invoice, type

ORDER_TYPES = {"supplier_payment": "Supplier Order", "customer_refund": "Customer Order"}
INVOICE_TYPES = {"supplier_payment": "Supplier Invoice for Payment", "customer_refund": "Sales Invoice for Payment"}
SETTLEMENT_REGISTERS = {"supplier_payment": "Supplier Settlements", "customer_refund": "Customer Settlements"}
MESSAGE_LINKS_CLEARED = "Договір рядка змінено: замовлення, документ розрахунків і рахунок іншого договору очищено"


def settlement_type_by_contract(row):
    """А3: in the mode «за договором» the type starts as «Борг»; the server splits the debt and the advance at posting."""
    if row.get("contract") and frappe.db.get_value("Counterparty Contract", row.contract, "settlement_mode") == "by_contract":
        row.settlement_type = "debt"


def _link_contract(doctype, name):
    """The contract of a linked document, None when the link or the field is missing."""
    if not (doctype and name) or not frappe.db.exists("DocType", doctype):
        return None
    if not frappe.get_meta(doctype).has_field("contract"):
        return None
    return frappe.db.get_value(doctype, name, "contract")


def _link_order(doctype, name):
    """The order of a linked document (customer or supplier order), (None, None) when it has none."""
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


def _fill_amount(row, amount):
    """A typed amount is kept; an empty one gets the balance when it is positive."""
    if float(row.get("payment_amount") or 0) == 0 and amount > 0:
        row.payment_amount = round(amount, 2)


def _fill_contract(row, contract):
    if contract and not row.get("contract"):
        row.contract = contract
        settlement_type_by_contract(row)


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
        if row.get("payment_request") and _link_contract("Payment Request", row.payment_request) not in (None, contract):
            row.payment_request = None
            cleared = True
    if cleared:
        frappe.msgprint(MESSAGE_LINKS_CLEARED)
    settlement_type_by_contract(row)
    _fill_vat_rate(doc, row)
    _recalculate_rows(doc)


@on_change(DOCTYPE, "payment_details.order")
def on_change_row_order(doc, row=None):
    if row is None or not row.get("order"):
        return
    if not row.get("order_type"):
        row.order_type = ORDER_TYPES.get(doc.get("operation_kind"))
    _fill_contract(row, _link_contract(row.order_type, row.order))
    _fill_amount(row, order_balance(row.order))
    _fill_vat_rate(doc, row)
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
    _fill_amount(row, settlement_document_debt(doc, document))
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
    _fill_amount(row, invoice_balance(row.invoice))
    _recalculate_rows(doc, refresh_rate=False)


@on_change(DOCTYPE, "payment_details.settlement_type")
def on_change_row_settlement_type(doc, row=None):
    """А3: «Борг» only in the mode «за договором»; «Аванс» clears the settlement document."""
    if row is None:
        return
    settlement_type_by_contract(row)
    if row.get("settlement_type") == "advance":
        row.settlement_document = None


# ---------------------------------------------------------------- GRO-124: table — amounts, rates, VAT


@on_change(DOCTYPE, "payment_details.payment_amount")
def on_change_row_payment_amount(doc, row=None):
    if row is None:
        return
    _recalculate_row(doc, row, refresh_rate=False)
    warn_refund_over_paid(doc, row)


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


def is_vat_payer(organization, date):
    """The organization is a VAT payer by its accounting policy on the date; False without a policy."""
    if not organization:
        return False
    return bool(
        frappe.db.get_value(
            "Accounting Policy",
            {"organization": organization, "valid_from": ["<=", str(date)[:10]]},
            "vat_payer",
            order_by="valid_from desc",
        )
    )


def _document_of(row, doc=None):
    """The document of the row: the given one, else the parent the row was appended to."""
    return doc if doc is not None else getattr(row, "parent_doc", None)


def default_vat_rate(row, doc=None):
    """The VAT rate of the contract of the row, else of its order, when the field exists there; else «Без ПДВ» for an
    organization that is not a VAT payer on the date of the document; else the constant default_vat_rate."""
    for doctype, name in (("Counterparty Contract", row.get("contract")), (row.get("order_type"), row.get("order"))):
        if name and frappe.db.exists("DocType", doctype) and frappe.get_meta(doctype).has_field("vat_rate"):
            value = frappe.db.get_value(doctype, name, "vat_rate")
            if value:
                return value
    parent = _document_of(row, doc)
    organization = parent.get("organization") if parent is not None else None
    if organization:
        from beeone_app.company.policy import policy_on_date

        policy = policy_on_date(organization, parent.get("posting_date") or frappe.utils.today())
        if policy is not None and not policy.get("vat_payer"):
            exempt = frappe.db.get_value("VAT Rate", "vat_exempt") or frappe.db.get_value(
                "VAT Rate", {"vat_kind": "exempt", "rate": 0, "disabled": 0}
            )
            if exempt:
                return exempt
    return frappe.db.get_single_value("BeeOne Settings", "default_vat_rate") or None


def paid_by_customer(doc, row):
    """The amount paid by the customer by the contract of the row: the settlements register, in the settlement currency."""
    if not row.get("contract"):
        return 0.0
    return float(
        frappe.db.sql(
            """select coalesce(sum(case direction when 'receipt' then abs(amount_currency)
            when 'expense' then -abs(amount_currency) else 0 end), 0)
            from `tabCustomer Settlements` where contract = %s""", (row.contract,)
        )[0][0]
        or 0
    )


def warn_refund_over_paid(doc, row):
    """A refund above what the customer paid is only a warning, it does not block the save."""
    if doc.get("operation_kind") != "customer_refund" or not row.get("contract"):
        return
    if float(row.get("payment_amount") or 0) > paid_by_customer(doc, row) + 0.005:
        frappe.msgprint("Повернення більше за сплачене покупцем", indicator="orange", alert=True)


# ---------------------------------------------------------------- GRO-122: choices of the header

KIND_OPTIONS = {"advance_issue": "use_advance_holders", "payroll": "use_payroll"}
RESTRICTED_KINDS = ("advance_issue", "payroll")
PAYROLL_STATES = ("approved", "partially_paid")
COUNTERPARTY_FLAGS = {"supplier_payment": "is_supplier", "customer_refund": "is_customer"}
MESSAGE_KIND = "Вид операції недоступний: відповідну опцію не ввімкнено"
MESSAGE_ORGANIZATION = "Немає доступу до організації"
MESSAGE_CASH_BOX = "Каса не належить організації"


def allowed_values(doctype):
    """The values of the catalog the session user may use (User Permission); None when the user is not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get(doctype)
    if not entries:
        return None
    return [entry.get("doc") for entry in entries]


def _restricted(doctype, filters):
    allowed = allowed_values(doctype)
    if allowed is not None:
        filters["name"] = ["in", allowed or [""]]
    return filters


def _kind_options_enabled(kind):
    """The functional option of the kind; kinds without an option are always available."""
    from beeone_app.company.settings import get_setting

    option = KIND_OPTIONS.get(kind)
    return not option or bool(get_setting(option))


@choice("Cash Payment", "organization", message=MESSAGE_ORGANIZATION)
def organization_choice(doc, row=None):
    return _restricted("Organization", {})


@choice("Cash Payment", "cash_box", message=MESSAGE_CASH_BOX)
def cash_box_choice(doc, row=None):
    return {"organization": doc.get("organization") or ""}


@choice("Cash Payment", "counterparty", message="Контрагент не підходить для цього виду операції")
def counterparty_choice(doc, row=None):
    filters = {}
    flag = COUNTERPARTY_FLAGS.get(doc.get("operation_kind"))
    if flag:
        filters[flag] = 1
    return filters


def _employees_of_organization(doc, date=None):
    """The employees of the organization not dismissed before the date."""
    rows = frappe.get_all(
        "Employee",
        filters={"organization": doc.get("organization") or "", "deletion_mark": 0},
        fields=["name", "dismissal_date"],
    )
    day = frappe.utils.getdate(date) if date else None
    return [r.name for r in rows if not (day and r.dismissal_date and frappe.utils.getdate(r.dismissal_date) < day)]


@choice("Cash Payment", "advance_holder", message="Співробітник не працює в організації на дату документа")
def advance_holder_choice(doc, row=None):
    return {"name": ["in", _employees_of_organization(doc, _date(doc)) or [""]]}


@choice("Cash Payment", "cashier", message="Співробітник не працює в організації")
def cashier_choice(doc, row=None):
    return {"organization": doc.get("organization") or ""}


def payroll_sheet_balance(sheet):
    from beeone_app.payroll.statement_payments import payout_rows

    return round(sum(r['amount'] for r in payout_rows(sheet)), 2)


@choice("Cash Payment", "payroll_sheet", message="Відомість не підходить: потрібна затверджена відомість організації з виплатою готівкою і залишком")
def payroll_sheet_choice(doc, row=None):
    sheets = frappe.get_all(
        "Payroll Statement",
        filters={
            "organization": doc.get("organization") or "",
            "state": ["in", list(PAYROLL_STATES)],
            "payout_method": "cash",
        },
        fields=["name", "total_amount", "paid_amount"],
    )
    names = [s.name for s in sheets if float(s.total_amount or 0) - float(s.paid_amount or 0) > 0.005]
    return {"name": ["in", names or [""]]}


@choice("Cash Payment", "bank_account", message="Рахунок не належить організації або закритий")
def bank_account_choice(doc, row=None):
    filters = {"owner": doc.get("organization") or "", "is_closed": 0}
    if doc.get("currency"):
        filters["currency"] = doc.currency
    return filters


@choice("Cash Payment", "cash_flow_item", message="Стаття призначена для надходжень")
def cash_flow_item_choice(doc, row=None):
    items = frappe.get_all(
        "Cash Flow Item", or_filters=[["direction", "=", "payment"], ["direction", "is", "not set"]], pluck="name"
    )
    return {"name": ["in", items or [""]]}


@choice("Cash Payment", "income_expense_item", message="Стаття не є статтею витрат")
def income_expense_item_choice(doc, row=None):
    return {"item_kind": "expense"}


@choice("Cash Payment", "business_line", message="Напрям діяльності позначено на видалення")
def business_line_choice(doc, row=None):
    return {"deletion_mark": 0}


# ---------------------------------------------------------------- GRO-133: column «Заявка» (payment_request)
# Source: docs/гроші/видаток-з-каси.md (Поведінка полів › ТЧ › Заявка; Перевірки › заявка).

OPEN_APPROVAL_STATE = "approved"
MESSAGE_REQUEST_NOT_APPROVED = "Заявка „{request}“ не погоджена"
MESSAGE_REQUEST_OVER_BALANCE = "Сума перевищує залишок за заявкою"


def payment_request_balance(request):
    """What is left to pay by the request: its amount minus what is already paid."""
    values = frappe.db.get_value("Payment Request", request, ["document_amount", "paid_amount"], as_dict=True)
    return round(float(values.document_amount or 0) - float(values.paid_amount or 0), 2) if values else 0.0


@on_change(DOCTYPE, "payment_details.payment_request")
def on_change_row_payment_request(doc, row=None):
    """The request gives the counterparty, the contract and the balance as the payment amount."""
    if row is None or not row.get("payment_request"):
        return
    values = frappe.db.get_value("Payment Request", row.payment_request, ["counterparty", "contract"], as_dict=True)
    if values:
        if values.counterparty and not doc.get("counterparty"):
            doc.counterparty = values.counterparty
        if values.contract:
            row.contract = values.contract
            settlement_type_by_contract(row)
    balance = payment_request_balance(row.payment_request)
    if balance > 0:
        row.payment_amount = balance
    _fill_vat_rate(doc, row)
    _recalculate_rows(doc, refresh_rate=False)


@choice("Cash Payment", "payment_details.payment_request", message=MESSAGE_REQUEST_NOT_APPROVED.replace("{request}", "{значення}"))
def row_payment_request_choice(doc, row=None):
    """The approved requests of the organization (and the counterparty) with a balance; the server check does the work at save."""
    if getattr(doc, "_action", None):
        return {}
    filters = {"approval_state": OPEN_APPROVAL_STATE, "organization": doc.get("organization") or ""}
    if doc.get("counterparty"):
        filters["counterparty"] = doc.counterparty
    open_requests = frappe.db.sql("select name from `tabPayment Request` where document_amount - paid_amount > 0.005")
    filters["name"] = ["in", [r[0] for r in open_requests] or [""]]
    return filters


def _requested_amounts(doc):
    asked = {}
    for row in _rows(doc):
        if row.get("payment_request"):
            asked[row.payment_request] = asked.get(row.payment_request, 0) + float(row.get("payment_amount") or 0)
    return asked


@totals(DOCTYPE)
def check_requests_approved(doc):
    """Server: the request of a row is approved. Skipped on the client recalculation and when the document is posted."""
    if not getattr(doc, "_action", None) or doc.get("docstatus") == 1 or doc.get("operation_kind") not in TABLE_KINDS:
        return
    for request in _requested_amounts(doc):
        if frappe.db.get_value("Payment Request", request, "approval_state") != OPEN_APPROVAL_STATE:
            frappe.throw(MESSAGE_REQUEST_NOT_APPROVED.format(request=request))


def check_requests_balance(doc):
    """GRO-125 п. 4: at posting the amount of a request does not exceed its balance (the document's own earlier
    posting, when it is edited in place, is not counted against it)."""
    if doc.get("operation_kind") not in TABLE_KINDS:
        return
    asked = _requested_amounts(doc)
    if not asked:
        return
    old = {}
    before = doc.get_doc_before_save() if doc.get("docstatus") == 1 and not doc.is_new() else None
    if before is not None:
        for row in before.get(TABLE) or []:
            if row.get("payment_request"):
                old[row.payment_request] = old.get(row.payment_request, 0) + float(row.get("payment_amount") or 0)
    for request, amount in asked.items():
        if not old and frappe.db.get_value("Payment Request", request, "approval_state") != OPEN_APPROVAL_STATE:
            frappe.throw(MESSAGE_REQUEST_NOT_APPROVED.format(request=request))
        if amount > payment_request_balance(request) + old.get(request, 0) + 0.005:
            frappe.throw(MESSAGE_REQUEST_OVER_BALANCE)


from beeone_app.money.doctype.cash_payment.cash_payment import register_submit_check  # noqa: E402

register_submit_check(check_requests_balance)


# GRO-337: kind «Інші розрахунки з контрагентами» (ledger_account, other_contract)
from beeone_app.money import settlement_account  # noqa: E402

settlement_account.register(DOCTYPE)
