# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Card Payment: behaviour of the header — creation, copy, date and time, kind, organization, acquiring contract,
currency, rate (GRO-215); counterparty, cash flow item, amount, card mask, authorization code, slip, comment (GRO-216);
the table «Розшифровка платежу»: contract, order, settlement document, invoice, settlement type (GRO-217).

Source: docs/гроші/операція-з-платіжною-карткою.md (Поведінка полів › Шапка › Номер … Курс і Кратність),
docs/гроші/надходження-в-касу.md#алгоритми (А1, А2). The algorithms А1, А2 are the shared ones of the money documents
(cash_payment_form: get_rate, _recalculate_rows).
"""

import re

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create, totals
from beeone_app.money import amounts
from beeone_app.money.doctype.cash_payment.cash_payment_form import (
    _fill_vat_rate,
    _recalculate_row,
    _recalculate_rows,
    _recalculate_vat,
    _same_currency,
    _user_organization,
    get_rate,
    is_vat_payer,
)
from beeone_app.money.doctype.cash_receipt.cash_receipt_form import (
    _fill_amount,
    _fill_contract,
    _link_contract,
    _link_order,
    _settlement_type_by_contract,
    invoice_balance,
    order_balance,
)

DOCTYPE = "Card Payment"
TABLE = "payment_details"

# А4: operation kind -> predefined id of the Cash Flow Item
CASH_FLOW_ITEMS = {"customer_payment": "acquiring", "customer_refund": "customer_receipts"}

CONFIRM_DATE = "Перерахувати курси за новою датою?"
CONFIRM_CLEAR = "Очистити несумісні поля й рядки?"
CONFIRM_ORGANIZATION = "Договір еквайрингу й договори в рядках буде очищено"
MESSAGE_TERMINAL = "Договір еквайрингу не належить організації / не використовується"
MESSAGE_KIND_OPTION = "Облік оплат карткою не ввімкнено"
MESSAGE_RATE = "Курс і кратність мають бути більшими за нуль"
MESSAGE_NOT_CUSTOMER = "Контрагент не є покупцем"
MESSAGE_FULL_CARD = "Не вводьте повний номер картки"
MESSAGE_CARD_FORMAT = "Номер картки може містити лише цифри й символ *"
MESSAGE_AMOUNT = "Сума документа має бути більшою за нуль"
CARD_MASK_RE = re.compile(r"^[0-9* ]*$")


def default_cash_flow_item(kind):
    """А4: the Cash Flow Item of the operation kind; None when it does not exist."""
    from beeone_app.money.data.cash_flow_items import get_predefined

    predefined_id = CASH_FLOW_ITEMS.get(kind or "")
    if not predefined_id:
        return None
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


def _date(doc):
    return str(doc.get("posting_date") or frappe.utils.today())[:10]


def _rows(doc):
    return list(doc.get(TABLE) or [])


def _has_amounts(doc):
    return float(doc.get("document_amount") or 0) > 0 or any(float(r.get("payment_amount") or 0) > 0 for r in _rows(doc))


def _apply_rate(doc):
    """А1: the rate of the currency on the document date; the accounting currency is 1/1; a missing rate is reported at save."""
    found = get_rate(doc.get("currency"), _date(doc))
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found


def _active_terminals(organization, retail_point=None):
    """Active, not deleted acquiring contracts of the organization (of the retail point, when given); two at most."""
    if not organization:
        return []
    filters = {"organization": organization, "is_inactive": 0, "deletion_mark": 0}
    if retail_point:
        filters["retail_point"] = retail_point
    return frappe.get_all("Acquiring Terminal", filters=filters, pluck="name", limit=2)


def default_terminal(organization):
    """The contract of the retail point of the user, else the only active contract of the organization."""
    point = frappe.db.get_value("User Default", {"user": frappe.session.user}, "warehouse")
    if point:
        found = _active_terminals(organization, point)
        if len(found) == 1:
            return found[0]
    found = _active_terminals(organization)
    return found[0] if len(found) == 1 else None


def _apply_terminal(doc):
    """The currency is the one of the acquiring contract; the rate follows it (А1, А2)."""
    terminal = doc.get("acquiring_terminal")
    currency = frappe.db.get_value("Acquiring Terminal", terminal, "currency") if terminal else None
    if currency:
        doc.currency = currency
    _apply_rate(doc)
    _recalculate_rows(doc)


def kind_allowed():
    from beeone_app.company.settings import get_setting

    return bool(get_setting("use_acquiring"))


@on_create(DOCTYPE)
def on_create_card_payment(doc):
    doc.operation_kind = "customer_payment"
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.document_amount = 0
    doc.organization = _user_organization()
    doc.acquiring_terminal = default_terminal(doc.organization)
    doc.exchange_rate, doc.exchange_multiplicity = 1.0, 1
    if doc.acquiring_terminal:
        doc.currency = frappe.db.get_value("Acquiring Terminal", doc.acquiring_terminal, "currency")
    _apply_rate(doc)
    doc.cash_flow_item = default_cash_flow_item(doc.operation_kind)


@on_copy(DOCTYPE)
def on_copy_card_payment(doc, source):
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.authorization_code = None
    doc.slip_number = None
    _apply_rate(doc)
    _recalculate_rows(doc)


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    if _has_amounts(doc):
        confirm(CONFIRM_DATE, key="recalculate_rates")
    _apply_rate(doc)
    _recalculate_rows(doc)


on_change(DOCTYPE, "posting_time")(on_change_posting_date)


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    if not kind_allowed():
        frappe.throw(MESSAGE_KIND_OPTION)
    if _rows(doc):
        confirm(CONFIRM_CLEAR, key="clear_incompatible")
        doc.set(TABLE, [])
        doc.document_amount = 0
    item = default_cash_flow_item(doc.get("operation_kind"))
    if item:
        doc.cash_flow_item = item


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    organization = doc.get("organization")
    if doc.get("acquiring_terminal") or any(r.get("contract") for r in _rows(doc)):
        confirm(CONFIRM_ORGANIZATION, key="clear_organization_fields")
    doc.acquiring_terminal = None
    for r in _rows(doc):
        r.contract = None
    doc.acquiring_terminal = default_terminal(organization)
    _apply_terminal(doc)


@on_change(DOCTYPE, "acquiring_terminal")
def on_change_acquiring_terminal(doc, row=None):
    _apply_terminal(doc)


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    """The currency is read-only: it changes only through the acquiring contract."""
    terminal = doc.get("acquiring_terminal")
    currency = frappe.db.get_value("Acquiring Terminal", terminal, "currency") if terminal else None
    if currency:
        doc.currency = currency


def _on_change_rate(doc, row=None):
    from beeone_app.company.settings import get_setting

    if doc.get("currency") and doc.currency == get_setting("accounting_currency"):
        doc.exchange_rate, doc.exchange_multiplicity = 1.0, 1
    _recalculate_rows(doc, refresh_rate=False)


on_change(DOCTYPE, "exchange_rate")(_on_change_rate)
on_change(DOCTYPE, "exchange_multiplicity")(_on_change_rate)


# ---------------------------------------------------------------- GRO-216: counterparty, items, amount, card, slip


def _single_contract(doc):
    """The only «З покупцем» contract of the counterparty with the organization, else None."""
    if not (doc.get("counterparty") and doc.get("organization")):
        return None
    found = frappe.get_all(
        "Counterparty Contract",
        filters={
            "counterparty": doc.counterparty,
            "organization": doc.organization,
            "contract_kind": "with_customer",
            "deletion_mark": 0,
        },
        pluck="name",
        limit=2,
    )
    return found[0] if len(found) == 1 else None


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    """Clears the contracts of the rows and fills the only contract of the counterparty."""
    for detail in _rows(doc):
        detail.contract = None
    if not doc.get("counterparty"):
        return
    contract = _single_contract(doc)
    if contract:
        for detail in _rows(doc):
            detail.contract = contract
    _recalculate_rows(doc)


def _calculate_amount(doc):
    """The document amount is read-only: the sum of the payment amounts of the rows."""
    doc.document_amount = round(sum(float(r.get("payment_amount") or 0) for r in _rows(doc)), 2)


def _saving(doc):
    return getattr(doc, "_action", None) not in (None, "cancel")


def _check_counterparty(doc):
    counterparty = doc.get("counterparty")
    values = (
        frappe.db.get_value("Counterparty", counterparty, ["is_group", "is_customer", "deletion_mark"], as_dict=True)
        if counterparty
        else None
    )
    if not values:
        return
    if values.is_group:
        frappe.throw(f"Контрагент „{counterparty}“ — група, вибрати можна лише елемент")
    if values.deletion_mark:
        frappe.throw(f"Контрагент „{counterparty}“ позначений на видалення")
    if not values.is_customer:
        frappe.throw(MESSAGE_NOT_CUSTOMER)


def _allowed_organizations():
    """The organizations the session user may use (User Permission); None when the user is not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    return [entry.get("doc") for entry in entries] if entries else None


def _check_kind_option(doc):
    if doc.get("operation_kind") and not kind_allowed():
        frappe.throw(MESSAGE_KIND_OPTION)


def _check_organization_access(doc):
    organization = doc.get("organization")
    allowed = _allowed_organizations()
    if organization and allowed is not None and organization not in allowed:
        frappe.throw("Немає доступу до організації", frappe.PermissionError)


def _check_cash_flow_item(doc):
    item = doc.get("cash_flow_item")
    if not item:
        return
    direction, title = frappe.db.get_value("Cash Flow Item", item, ["direction", "title"]) or (None, item)
    if direction == "payment":
        frappe.throw(f"Стаття „{title or item}“ призначена для виплат")


def _check_card_mask(doc):
    mask = (doc.get("card_mask") or "").strip()
    if not mask:
        return
    if not CARD_MASK_RE.match(mask):
        frappe.throw(MESSAGE_CARD_FORMAT)
    if "*" not in mask and len(re.sub(r"\D", "", mask)) >= 16:
        frappe.throw(MESSAGE_FULL_CARD)


def _warn_duplicate_slip(doc):
    """A warning, not an error: the slip is unique within the acquiring contract and the day."""
    slip = (doc.get("slip_number") or "").strip()
    if not (slip and doc.get("acquiring_terminal")):
        return
    filters = {
        "slip_number": slip,
        "acquiring_terminal": doc.acquiring_terminal,
        "posting_date": _date(doc),
        "deletion_mark": 0,
    }
    if doc.get("name") and not doc.is_new():
        filters["name"] = ["!=", doc.name]
    if frappe.db.exists(DOCTYPE, filters):
        frappe.msgprint(f"Операція зі слипом {slip} вже є", indicator="orange", alert=True)


@totals(DOCTYPE)
def check_header_fields(doc):
    """GRO-216: the amount follows the rows; the checks of the fields run at save only."""
    _calculate_amount(doc)
    _calculate_vat(doc)
    if not _saving(doc):
        return
    _check_kind_option(doc)
    _check_organization_access(doc)
    _check_row_amounts(doc)
    _check_counterparty(doc)
    _check_cash_flow_item(doc)
    if float(doc.get("document_amount") or 0) <= 0:
        frappe.throw(MESSAGE_AMOUNT)
    _check_card_mask(doc)
    _warn_duplicate_slip(doc)


# ---------------------------------------------------------------- choices
#
# The filters of the form; at save the platform applies them with the name of the value, so while a document is being
# saved (_action is set by Frappe only in save/submit) they answer «no restriction» and the messages are thrown by the
# checks below.


def _choice(fieldname, **kwargs):
    def decorator(fn):
        def wrapper(doc, row=None):
            return {} if getattr(doc, "_action", None) else fn(doc, row)

        wrapper.__name__ = fn.__name__
        choice(DOCTYPE, fieldname, **kwargs)(wrapper)
        return fn

    return decorator


@_choice("operation_kind")
def operation_kind_choice(doc, row=None):
    return {"name": ["in", list(CASH_FLOW_ITEMS)]} if kind_allowed() else {"name": ["in", []]}


@_choice("organization")
def organization_choice(doc, row=None):
    allowed = _allowed_organizations()
    return {} if allowed is None else {"name": ["in", allowed or [""]]}


@_choice("acquiring_terminal", message=MESSAGE_TERMINAL)
def acquiring_terminal_choice(doc, row=None):
    return {"organization": doc.get("organization") or "", "is_inactive": 0, "deletion_mark": 0}


@_choice("counterparty", allow_groups=True)
def counterparty_choice(doc, row=None):
    return {"is_group": 0, "deletion_mark": 0, "is_customer": 1}


@_choice("cash_flow_item")
def cash_flow_item_choice(doc, row=None):
    return {"direction": ["!=", "payment"], "is_group": 0, "deletion_mark": 0}


@_choice("currency")
def currency_choice(doc, row=None):
    terminal = doc.get("acquiring_terminal")
    currency = frappe.db.get_value("Acquiring Terminal", terminal, "currency") if terminal else None
    return {"name": currency} if currency else {}


@totals(DOCTYPE)
def check_header(doc):
    """Server checks of GRO-215: the acquiring contract, the currency, the rate."""
    from beeone_app.company.settings import get_setting

    terminal = doc.get("acquiring_terminal")
    if terminal:
        values = frappe.db.get_value(
            "Acquiring Terminal", terminal, ["organization", "is_inactive", "deletion_mark", "currency"], as_dict=True
        )
        if values and (
            values.organization != doc.get("organization") or values.is_inactive or values.deletion_mark
        ):
            frappe.throw(MESSAGE_TERMINAL)
        if values and doc.get("currency") and values.currency != doc.currency:
            frappe.throw("Валюта документа має збігатися з валютою договору")
    if doc.get("currency") and doc.currency == get_setting("accounting_currency"):
        doc.exchange_rate, doc.exchange_multiplicity = 1.0, 1
    elif float(doc.get("exchange_rate") or 0) <= 0 or int(doc.get("exchange_multiplicity") or 0) < 1:
        frappe.throw(MESSAGE_RATE)


# ---------------------------------------------------------------- GRO-217: table «Розшифровка платежу»
#
# Source: docs/гроші/операція-з-платіжною-карткою.md (Поведінка полів › ТЧ Розшифровка платежу), the rows behave as in
# the cash receipt (docs/гроші/надходження-в-касу.md#тч-розшифровка-платежу). Both kinds work with the customer.

CONTRACT_KINDS = ("with_customer",)
ORDER_TYPE = "Customer Order"
SETTLEMENT_DOCUMENT_TYPES = ("Sales Shipment", "Customer Return", "Customer Order")
INVOICE_TYPE = "Sales Invoice for Payment"
SETTLEMENT_REGISTER = "Customer Settlements"
OPEN_STATE_GROUPS = ("open", "in_progress")
EPSILON = 0.005
MESSAGE_LINKS_CLEARED = "Договір рядка змінено: замовлення, документ розрахунків і рахунок іншого договору очищено"


def _settlement_document_debt(document_type, document):
    """А3: the debt by the settlement document by «Customer Settlements»; the returned document (a refund) is negative."""
    value = float(
        frappe.db.sql(
            f"""select coalesce(sum(amount_currency), 0) from `tab{SETTLEMENT_REGISTER}`
            where settlement_document_type = %s and settlement_document = %s and settlement_type = 'debt'""",
            (document_type, document),
        )[0][0]
        or 0
    )
    return value


def _debt_amount(doc, value):
    return abs(value) if doc.get("operation_kind") == "customer_refund" else value


def _settlement_mode(row):
    if not row.get("contract"):
        return None
    return frappe.db.get_value("Counterparty Contract", row.contract, "settlement_mode")


def _renumber(doc):
    for index, row in enumerate(_rows(doc), 1):
        row.idx = index


def _orders_kept():
    from beeone_app.company.settings import get_setting

    return bool(get_setting("plan_payment_in_orders"))


@on_change(DOCTYPE, "payment_details.contract")
def on_change_row_contract(doc, row=None):
    """Recalculates the settlement rate and clears the links of another contract."""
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
    _fill_vat_rate(doc, row)
    _recalculate_rows(doc)


@on_change(DOCTYPE, "payment_details.order")
def on_change_row_order(doc, row=None):
    if row is None or not row.get("order"):
        return
    row.order_type = ORDER_TYPE
    _fill_contract(row, _link_contract(ORDER_TYPE, row.order))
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
    _fill_amount(doc, row, _debt_amount(doc, _settlement_document_debt(document_type, document)))
    row.settlement_type = "debt"
    _recalculate_rows(doc, refresh_rate=False)


@on_change(DOCTYPE, "payment_details.invoice")
def on_change_row_invoice(doc, row=None):
    if row is None or not row.get("invoice"):
        return
    row.invoice_type = INVOICE_TYPE
    _fill_contract(row, _link_contract(INVOICE_TYPE, row.invoice))
    order_type, order = _link_order(INVOICE_TYPE, row.invoice)
    if order and not row.get("order"):
        row.order_type, row.order = order_type, order
    _fill_amount(doc, row, invoice_balance(row.invoice))
    _recalculate_rows(doc, refresh_rate=False)


@on_change(DOCTYPE, "payment_details.settlement_type")
def on_change_row_settlement_type(doc, row=None):
    """А3: editable in the mode «за документами» only; «Аванс» clears the settlement document."""
    if row is None:
        return
    _settlement_type_by_contract(row)
    if row.get("settlement_type") == "advance":
        row.settlement_document = None


# choices of the rows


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
    return {
        "counterparty": doc.get("counterparty") or "",
        "organization": doc.get("organization") or "",
        "contract_kind": ["in", list(CONTRACT_KINDS)],
        "deletion_mark": 0,
    }


@_choice("payment_details.order")
def row_order_choice(doc, row=None):
    filters = _row_scope(doc, row, ORDER_TYPE)
    states = frappe.get_all(
        "Customer Order State", filters={"state_group": ["in", list(OPEN_STATE_GROUPS)]}, pluck="name"
    )
    filters["order_state"] = ["in", states or [""]]
    return filters


def _settlement_document_names(doctype):
    """Documents of the type with an open debt by «Customer Settlements» (a refund returns a document: debt below zero)."""
    rows = frappe.db.sql(
        f"""select settlement_document from `tab{SETTLEMENT_REGISTER}` where settlement_document_type = %s
        and settlement_type = 'debt' group by settlement_document having abs(sum(amount_currency)) > {EPSILON}""",
        (doctype,),
    )
    return [r[0] for r in rows]


@_choice("payment_details.settlement_document")
def row_settlement_document_choice(doc, row=None):
    doctype = row.get("settlement_document_type") if row else None
    if doctype not in SETTLEMENT_DOCUMENT_TYPES:
        return {"docstatus": 1}
    filters = _row_scope(doc, row, doctype)
    filters["name"] = ["in", _settlement_document_names(doctype) or [""]]
    return filters


@_choice("payment_details.invoice")
def row_invoice_choice(doc, row=None):
    filters = _row_scope(doc, row, INVOICE_TYPE)
    unpaid = frappe.db.sql(
        f"select invoice from `tabInvoices for Payment Register` group by invoice having sum(amount) > {EPSILON}"
    )
    filters["name"] = ["in", [r[0] for r in unpaid] or [""]]
    return filters


# server checks of the rows


def _belongs(doc, row, doctype, name):
    """The linked document has the counterparty and the contract of the row (when it has such fields)."""
    if not (doctype and frappe.db.exists("DocType", doctype)):
        return True
    meta = frappe.get_meta(doctype)
    fields = [f for f in ("counterparty", "contract") if meta.has_field(f)]
    values = frappe.db.get_value(doctype, name, fields, as_dict=True)
    if not values:
        return False
    if values.get("counterparty") and doc.get("counterparty") and values.counterparty != doc.counterparty:
        return False
    return not (values.get("contract") and row.get("contract") and values.contract != row.contract)


def _check_row_contract(doc, row):
    from beeone_app.company.settings import get_setting

    if not row.get("contract"):
        if get_setting("use_contracts"):
            frappe.throw(f"У рядку {row.idx} не вибрано договір")
        return
    values = frappe.db.get_value(
        "Counterparty Contract", row.contract, ["counterparty", "organization", "contract_kind"], as_dict=True
    )
    if not (
        values
        and values.counterparty == doc.get("counterparty")
        and values.organization == doc.get("organization")
        and values.contract_kind in CONTRACT_KINDS
    ):
        frappe.throw(f"Договір „{row.contract}“ не належить контрагенту / організації / виду операції")


def _check_row_order(doc, row):
    order = row.get("order")
    if not order:
        if _orders_kept():
            frappe.throw(f"У рядку {row.idx} не вибрано замовлення")
        return
    values = frappe.db.get_value(ORDER_TYPE, order, ["docstatus", "order_state"], as_dict=True)
    group = frappe.db.get_value("Customer Order State", values.order_state, "state_group") if values else None
    if group == "canceled":
        frappe.throw(f"Замовлення „{order}“ скасоване")
    if not values or values.docstatus != 1 or group not in OPEN_STATE_GROUPS or not _belongs(doc, row, ORDER_TYPE, order):
        frappe.throw(f"Замовлення „{order}“ не належить договору / стан завершено")


def _check_row_settlement_document(doc, row):
    document = row.get("settlement_document")
    if not document:
        if row.get("settlement_type") == "debt" and _settlement_mode(row) == "by_documents":
            frappe.throw(f"У рядку {row.idx} вкажіть документ розрахунків")
        return
    doctype = row.get("settlement_document_type")
    if doctype not in SETTLEMENT_DOCUMENT_TYPES:
        frappe.throw(f"Документ розрахунків „{document}“ не належить договору або не має боргу")
    debt = _settlement_document_debt(doctype, document)
    has_debt = abs(debt) > EPSILON if doc.get("operation_kind") == "customer_refund" else debt > EPSILON
    if not has_debt or not _belongs(doc, row, doctype, document):
        frappe.throw(f"Документ розрахунків „{document}“ не належить договору або не має боргу")


def _check_row_invoice(doc, row):
    invoice = row.get("invoice")
    if not invoice:
        return
    if frappe.db.get_value(INVOICE_TYPE, invoice, "docstatus") != 1:
        frappe.throw(f"Рахунок „{invoice}“ не проведений")
    if invoice_balance(invoice) <= EPSILON or not _belongs(doc, row, INVOICE_TYPE, invoice):
        frappe.throw(f"Рахунок „{invoice}“ не належить контрагенту / вже оплачений")


@totals(DOCTYPE)
def check_rows(doc):
    """GRO-217: the numbering of the rows; the checks of the links run at save only."""
    _renumber(doc)
    if not _saving(doc):
        return
    for row in _rows(doc):
        _settlement_type_by_contract(row)  # «Тип розрахунків» is editable in the mode «за документами» only
        _check_row_contract(doc, row)
        _check_row_order(doc, row)
        _check_row_settlement_document(doc, row)
        _check_row_invoice(doc, row)


# ---------------------------------------------------------------- GRO-218: table — rates, amounts, VAT, totals
#
# Source: docs/гроші/операція-з-платіжною-карткою.md (Поведінка полів › ТЧ Розшифровка платежу › Курс розрахунків …
# ПДВ; Підсумки документа), algorithms А2, А5 of надходження-в-касу.md. The formulas are in beeone_app/money/amounts.py,
# the row recalculation is the shared one of the money documents (cash_payment_form._recalculate_row).
# The checks of the rows are in the @totals hook (T-2156 D3): check_header_fields calls _check_row_amounts.


def _calculate_vat(doc):
    """А5: the VAT of a row follows its amount and rate; the VAT total is Σ vat_amount (the commission is not counted)."""
    rows = _rows(doc)
    for row in rows:
        _recalculate_vat(row)
    doc.total_vat = round(sum(float(r.get("vat_amount") or 0) for r in rows), 2)


def _check_row_amounts(doc):
    payer = is_vat_payer(doc.get("organization"), _date(doc))
    for row in _rows(doc):
        number = row.idx
        payment = float(row.get("payment_amount") or 0)
        if payment <= 0:
            frappe.throw(f"Сума платежу в рядку {number} має бути більшою за нуль")
        if float(row.get("settlement_amount") or 0) <= 0:
            frappe.throw(f"Сума розрахунків у рядку {number} має бути більшою за нуль")
        if float(row.get("settlement_rate") or 0) <= 0:
            frappe.throw(f"Курс розрахунків у рядку {number} має бути більшим за нуль")
        if int(row.get("settlement_multiplicity") or 0) < 1:
            frappe.throw(f"Кратність розрахунків у рядку {number} має бути не меншою за 1")
        if payer and not row.get("vat_rate"):
            frappe.throw(f"Не вибрано ставку ПДВ у рядку {number}")
        if row.get("vat_rate") and frappe.db.get_value("VAT Rate", row.vat_rate, "disabled"):
            frappe.throw(f"Ставку ПДВ „{row.vat_rate}“ вимкнено")
        if not 0 <= float(row.get("vat_amount") or 0) <= payment:
            frappe.throw(f"ПДВ у рядку {number} має бути в межах від нуля до суми платежу")


@on_change(DOCTYPE, "payment_details.payment_amount")
def on_change_row_payment_amount(doc, row=None):
    """The settlement amount, the VAT and the document amount follow the payment amount."""
    if row is None:
        return
    _recalculate_row(doc, row, refresh_rate=False)
    _calculate_amount(doc)
    _calculate_vat(doc)


def _on_change_row_rate(doc, row=None):
    if row is not None:
        _recalculate_row(doc, row, refresh_rate=False)


on_change(DOCTYPE, "payment_details.settlement_rate")(_on_change_row_rate)
on_change(DOCTYPE, "payment_details.settlement_multiplicity")(_on_change_row_rate)


@on_change(DOCTYPE, "payment_details.settlement_amount")
def on_change_row_settlement_amount(doc, row=None):
    """А2: editable when the currencies differ (the rate is found back); with the same currency the amount is put back."""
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
        _calculate_vat(doc)


@on_change(DOCTYPE, "payment_details.vat_amount")
def on_change_row_vat_amount(doc, row=None):
    """А5: read-only, a typed value is put back."""
    if row is not None:
        _recalculate_vat(row)
        _calculate_vat(doc)


@choice(DOCTYPE, "payment_details.vat_rate")
def row_vat_rate_choice(doc, row=None):
    """Active VAT rates only; the filter is empty at save, `_check_row_amounts` throws the message."""
    return {} if getattr(doc, "_action", None) else {"disabled": 0}


def expected_credit(doc):
    """А6 (beeone_app.money.doctype.card_payment.card_payment_amounts): the amount to be credited by the acquirer."""
    from beeone_app.money.doctype.card_payment.card_payment_amounts import expected_credit as calculate

    return calculate(doc)
