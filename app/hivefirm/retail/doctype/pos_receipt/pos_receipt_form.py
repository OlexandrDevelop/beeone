# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Receipt: header behaviour (ROZ-070), «При зміні» of the «Запаси» columns and the document totals (ROZ-073).

Source of truth: docs/роздріб/чек.md, "Поведінка полів › Шапка".
"""

import uuid

import frappe
from frappe.utils import getdate, nowdate, nowtime

from hivefirm.core.forms import on_change, on_copy, on_create, totals
from hivefirm.retail import amounts

DOCTYPE = "POS Receipt"
MANAGER_ROLE = "Керівник"
CURRENCY = "UAH"
REGISTER_FIELDS = ("organization", "store", "warehouse", "price_type", "acquiring_contract", "business_line")
COPY_CLEARED = (
    "fiscal_code", "fiscal_datetime", "fiscal_qr", "provider_message", "cash_received", "change", "retail_report",
)
VAT_RATE_MANAGER_ONLY = "Змінювати ставку ПДВ у чеку може лише керівник"


def _get(obj, field, default=None):
    value = obj.get(field) if hasattr(obj, "get") else getattr(obj, field, None)
    return default if value is None else value


def _set(obj, field, value):
    if isinstance(obj, dict):
        obj[field] = value
    elif hasattr(obj, "set") and callable(obj.set):
        obj.set(field, value)
    else:
        setattr(obj, field, value)


def _rate_percent(row):
    vat_rate = _get(row, "vat_rate")
    if not vat_rate:
        return 0
    return frappe.db.get_value("VAT Rate", vat_rate, "rate") or 0


def _gross(row):
    return amounts.gross_of(_get(row, "qty"), _get(row, "price"))


def _recalc_amounts(row):
    result = amounts.row_amounts(
        _get(row, "qty"), _get(row, "price"), _get(row, "discount_amount"), _rate_percent(row)
    )
    for field, value in result.items():
        _set(row, field, float(value))


def _recalc_row_by_percent(row):
    discount = amounts.discount_from_percent(_gross(row), _get(row, "discount_percent"))
    _set(row, "discount_amount", float(discount))
    _recalc_amounts(row)


def _recalc_vat_only(row):
    result = amounts.row_amounts(
        _get(row, "qty"), _get(row, "price"), _get(row, "discount_amount"), _rate_percent(row)
    )
    _set(row, "vat_amount", float(result["vat_amount"]))
    _set(row, "total", float(result["total"]))


@on_change(DOCTYPE, "inventory.qty")
def on_change_qty(doc, row=None):
    if row is not None:
        _recalc_row_by_percent(row)


@on_change(DOCTYPE, "inventory.price")
def on_change_price(doc, row=None):
    if row is not None:
        _recalc_row_by_percent(row)


@on_change(DOCTYPE, "inventory.discount_percent")
def on_change_discount_percent(doc, row=None):
    if row is not None:
        _recalc_row_by_percent(row)


@on_change(DOCTYPE, "inventory.discount_amount")
def on_change_discount_amount(doc, row=None):
    if row is None:
        return
    percent = amounts.percent_from_amount(_gross(row), _get(row, "discount_amount"))
    _set(row, "discount_percent", float(percent))
    _recalc_amounts(row)


@on_change(DOCTYPE, "inventory.vat_rate")
def on_change_vat_rate(doc, row=None):
    if row is None:
        return
    if frappe.session.user != "Administrator" and MANAGER_ROLE not in frappe.get_roles():
        frappe.throw(VAT_RATE_MANAGER_ONLY, exc=frappe.PermissionError)
    _recalc_vat_only(row)


def recalc_vat(doc):
    """Reset the rate of every row from its item (or «Без ПДВ» for a non-taxable receipt) and recompute VAT."""
    exempt = None
    if _get(doc, "vat_taxation") == "not_taxable":
        exempt = frappe.db.get_value("VAT Rate", {"vat_kind": "exempt"}, "name")
    for row in _get(doc, "inventory", []):
        item = _get(row, "item")
        rate = exempt or (frappe.db.get_value("Item", item, "vat_rate") if item else None) or _get(row, "vat_rate")
        _set(row, "vat_rate", rate)
        _recalc_vat_only(row)
    _recalc_totals(doc)


def _renumber(doc):
    for index, row in enumerate(_get(doc, "inventory", []), start=1):
        _set(row, "idx", index)


def _recalc_totals(doc):
    result = amounts.document_totals(_get(doc, "inventory", []))
    for field, value in result.items():
        _set(doc, field, float(value))


@totals(DOCTYPE)
def calc_pos_receipt_totals(doc):
    _renumber(doc)
    _recalc_totals(doc)


# ---------------------------------------------------------------- header (ROZ-070)


def _open_shift(register):
    """The open shift of the register; None when there is none."""
    if not register:
        return None
    filters = {"pos_register": register, "shift_state": "open", "deletion_mark": 0}
    found = frappe.get_all(
        "POS Shift", filters=filters, pluck="name", order_by="creation desc", limit=1, ignore_permissions=True
    )
    return found[0] if found else None


def _open_shift_register_of_cashier(user):
    """The register of the single open shift of the cashier; None when there is none or several."""
    found = frappe.get_all(
        "POS Shift",
        filters={"cashier": user, "shift_state": "open", "deletion_mark": 0},
        pluck="pos_register",
        limit=2,
        ignore_permissions=True,
    )
    return found[0] if len(found) == 1 else None


def _policy_taxation(doc):
    """`vat_taxation` by the accounting policy on the date of the receipt; None without a policy."""
    organization = _get(doc, "organization")
    if not organization:
        return None
    vat_payer = frappe.db.get_value(
        "Accounting Policy",
        {"organization": organization, "valid_from": ["<=", getdate(_get(doc, "posting_date") or nowdate())]},
        "vat_payer",
        order_by="valid_from desc",
    )
    if vat_payer is None:
        return None
    return "taxable" if vat_payer else "not_taxable"


def fill_from_register(doc):
    """Item 2: the fields that come from the register, the open shift and the accounting policy."""
    register = _get(doc, "pos_register")
    values = {}
    if register:
        values = (
            frappe.db.get_value(
                "POS Register",
                register,
                [*REGISTER_FIELDS, "retail_customer", "retail_contract"],
                as_dict=True,
            )
            or {}
        )
    for field in REGISTER_FIELDS:
        _set(doc, field, values.get(field))
    _set(doc, "counterparty", values.get("retail_customer"))
    _set(doc, "contract", values.get("retail_contract"))
    _set(doc, "shift", _open_shift(register))
    taxation = _policy_taxation(doc)
    if taxation:
        _set(doc, "vat_taxation", taxation)


def recalc_prices(doc):
    """Recalculate the prices of «Запаси» after the register (price type) changed.

    The price fill of the rows is ROZ-072; until it is registered the amounts and the totals of the rows are recomputed.
    """
    for row in _get(doc, "inventory", []):
        _recalc_amounts(row)
    _recalc_totals(doc)


@on_create(DOCTYPE)
def on_create_pos_receipt(doc):
    _set(doc, "posting_date", nowdate())
    _set(doc, "posting_time", nowtime())
    _set(doc, "receipt_uid", str(uuid.uuid4()))
    _set(doc, "cashier", frappe.session.user)
    _set(doc, "receipt_status", "draft")
    _set(doc, "fiscal_mode", "online")
    _set(doc, "currency", CURRENCY)
    _set(doc, "amount_includes_vat", 1)
    _set(doc, "pos_register", _open_shift_register_of_cashier(frappe.session.user))
    fill_from_register(doc)


@on_change(DOCTYPE, "pos_register")
def on_change_pos_register(doc, row=None):
    fill_from_register(doc)
    recalc_prices(doc)


@on_copy(DOCTYPE)
def on_copy_pos_receipt(doc, source):
    _set(doc, "receipt_uid", str(uuid.uuid4()))
    _set(doc, "posting_date", nowdate())
    _set(doc, "posting_time", nowtime())
    _set(doc, "receipt_status", "draft")
    _set(doc, "fiscal_mode", "online")
    for field in COPY_CLEARED:
        _set(doc, field, None)
    _set(doc, "pos_register", _get(source, "pos_register"))
    _set(doc, "discount_card", _get(source, "discount_card"))
    _set(doc, "shift", _open_shift(_get(source, "pos_register")))
    _set(doc, "serial_numbers", [])
    _set(doc, "payments", [])


# ---------------------------------------------------------------- customer, card, price type, VAT, e-mail (ROZ-071)

CONTRACT_KIND = "with_customer"


def _main_contract(counterparty, organization):
    """The main contract «З покупцем» of the counterparty for the organization; None when there is none."""
    if not counterparty:
        return None
    main = frappe.db.get_value("Counterparty", counterparty, "main_contract")
    if not main:
        return None
    filters = {"name": main, "contract_kind": CONTRACT_KIND, "deletion_mark": 0}
    if organization:
        filters["organization"] = organization
    return main if frappe.db.exists("Counterparty Contract", filters) else None


def _retail_customer(doc):
    register = _get(doc, "pos_register")
    return frappe.db.get_value("POS Register", register, "retail_customer") if register else None


def recalc_discounts(doc):
    """Discount of every row by the discount card of the receipt (0 without a card), then the totals.

    The discount-type rules of the receipt are ROZ-074; until they are registered only the card percent applies.
    """
    card = _get(doc, "discount_card")
    percent = float(frappe.db.get_value("Discount Card", card, "current_percent") or 0) if card else 0
    for row in _get(doc, "inventory", []):
        _set(row, "discount_percent", percent)
        _recalc_row_by_percent(row)
    _recalc_totals(doc)


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    counterparty = _get(doc, "counterparty")
    _set(doc, "contract", _main_contract(counterparty, _get(doc, "organization")))
    _set(doc, "receipt_email", default_receipt_email(doc))
    recalc_discounts(doc)


@on_change(DOCTYPE, "discount_card")
def on_change_discount_card(doc, row=None):
    card = _get(doc, "discount_card")
    if card:
        owner = frappe.db.get_value("Discount Card", card, "owner_counterparty")
        if owner:
            _set(doc, "counterparty", owner)
            _set(doc, "contract", _main_contract(owner, _get(doc, "organization")))
    else:
        register = _get(doc, "pos_register")
        values = (
            frappe.db.get_value("POS Register", register, ["retail_customer", "retail_contract"], as_dict=True)
            if register
            else None
        )
        if values:
            _set(doc, "counterparty", values.get("retail_customer"))
            _set(doc, "contract", values.get("retail_contract"))
    _set(doc, "receipt_email", default_receipt_email(doc))
    recalc_discounts(doc)


@on_change(DOCTYPE, "price_type")
def on_change_price_type(doc, row=None):
    recalc_prices(doc)


@on_change(DOCTYPE, "vat_taxation")
def on_change_vat_taxation(doc, row=None):
    recalc_vat(doc)


@on_change(DOCTYPE, "amount_includes_vat")
def on_change_amount_includes_vat(doc, row=None):
    """No behaviour: in retail the prices always include VAT."""


@on_change(DOCTYPE, "contract")
def on_change_contract(doc, row=None):
    """No behaviour."""


@on_change(DOCTYPE, "receipt_email")
def on_change_receipt_email(doc, row=None):
    """No behaviour: the e-mail is sent after the fiscalization (ROZ-080)."""


def default_receipt_email(doc):
    """Default of `receipt_email`: the main e-mail of a counterparty other than the register's retail customer."""
    counterparty = _get(doc, "counterparty")
    if not counterparty or counterparty == _retail_customer(doc):
        return None
    return frappe.db.get_value("Counterparty", counterparty, "main_email") or None
