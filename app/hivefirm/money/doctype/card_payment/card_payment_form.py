# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Card Payment: behaviour of the header — creation, copy, date and time, kind, organization, acquiring contract,
currency, rate (GRO-215); counterparty, cash flow item, amount, card mask, authorization code, slip, comment (GRO-216).

Source: docs/гроші/операція-з-платіжною-карткою.md (Поведінка полів › Шапка › Номер … Курс і Кратність),
docs/гроші/надходження-в-касу.md#алгоритми (А1, А2). The algorithms А1, А2 are the shared ones of the money documents
(cash_payment_form: get_rate, _recalculate_rows).
"""

import re

import frappe

from hivefirm.core.choice import choice
from hivefirm.core.forms import confirm, on_change, on_copy, on_create, totals
from hivefirm.money.doctype.cash_payment.cash_payment_form import _recalculate_rows, _user_organization, get_rate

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
    from hivefirm.money.data.cash_flow_items import get_predefined

    predefined_id = CASH_FLOW_ITEMS.get(kind or "")
    if not predefined_id:
        return None
    try:
        return get_predefined(predefined_id)
    except KeyError:
        pass
    # the predefined items are missing (a site installed without them): create them once, idempotently
    from hivefirm.money.install import create_cash_flow_items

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
    from hivefirm.company.settings import get_setting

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
    from hivefirm.company.settings import get_setting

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
    if not _saving(doc):
        return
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
    from hivefirm.company.settings import get_setting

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
