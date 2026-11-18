# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Receipt: header behaviour (ROZ-070), «При зміні» of the «Запаси» columns and the document totals (ROZ-073),
«Оплата», cash received and change (ROZ-075).

Source of truth: docs/роздріб/чек.md, "Поведінка полів › Шапка".
"""

import uuid

import frappe
from frappe.utils import getdate, nowdate, nowtime

from hivefirm.core.forms import on_change, on_copy, on_create, totals
from hivefirm.retail import amounts, barcodes, pricing_adapter

DOCTYPE = "POS Receipt"
MANAGER_ROLE = "Керівник"
CURRENCY = "UAH"
REGISTER_FIELDS = ("organization", "store", "warehouse", "price_type", "acquiring_contract", "business_line")
COPY_CLEARED = (
    "fiscal_code", "fiscal_datetime", "fiscal_qr", "provider_message", "cash_received", "change", "retail_report",
)
PRICE_EDITOR_ROLES = ("Керівник", "Менеджер з цін", "Адміністратор")  # roles with the right «Зміна цін» (change_prices)
PRICE_MANAGER_ONLY = "Змінювати ціну в чеку може лише керівник"
NO_PRICE = "Для „{0}“ не задано ціну (вид цін „{1}“)"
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
    if row is None:
        return
    if frappe.session.user != "Administrator" and not set(PRICE_EDITOR_ROLES) & set(frappe.get_roles()):
        frappe.throw(PRICE_MANAGER_ONLY, exc=frappe.PermissionError)
    _recalc_row_by_percent(row)
    _recalc_totals(doc)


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
    _recalc_payments(doc)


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


def _price_type_title(price_type):
    return (frappe.db.get_value("Price Type", price_type, "title") if price_type else None) or price_type


def _item_title(item):
    return frappe.db.get_value("Item", item, "item_name") or item


def _row_price(doc, row, throw=False):
    """А2: price of the row by the price type of the receipt, the date, the UOM and the variant."""
    price_type = _get(doc, "price_type")
    price = pricing_adapter.get_price(
        price_type, _get(row, "item"), _get(row, "item_variant"), _get(row, "uom"), _get(doc, "posting_date") or nowdate()
    )
    if price is None and throw:
        frappe.throw(NO_PRICE.format(_item_title(_get(row, "item")), _price_type_title(price_type)))
    return price


def _fill_price(doc, row, throw=False):
    price = _row_price(doc, row, throw)
    if price is not None:
        _set(row, "price", float(amounts.round2(price)))
    return price


def recalc_prices(doc):
    """А2: every row gets its price by the price type of the receipt and its UOM, then amounts and totals.

    A row without a price in the price type keeps its current price.
    """
    for row in _get(doc, "inventory", []):
        _fill_price(doc, row)
        _recalc_row_by_percent(row)
    _recalc_totals(doc)


def _uom_factor(item, uom):
    if not item or not uom:
        return 1
    if uom == frappe.db.get_value("Item", item, "stock_uom"):
        return 1
    return frappe.db.get_value("Item UOM", {"item": item, "uom": uom}, "conversion_factor") or 1


def _main_barcode(item):
    found = frappe.get_all(
        "Item Barcode", filters={"item": item}, pluck="barcode", order_by="creation asc", limit=1, ignore_permissions=True
    )
    return found[0] if found else None


def _vat_rate_of_item(doc, item):
    if _get(doc, "vat_taxation") == "not_taxable":
        exempt = frappe.db.get_value("VAT Rate", {"vat_kind": "exempt"}, "name")
        if exempt:
            return exempt
    return frappe.db.get_value("Item", item, "vat_rate")


def _barcode_uom(row):
    """UOM of the barcode of the row when it belongs to the item of the row."""
    code = _get(row, "barcode")
    if not code:
        return None
    return frappe.db.get_value("Item Barcode", {"barcode": code, "item": _get(row, "item")}, "uom")


def _fill_row_by_item(doc, row, uom=None, barcode=None, throw=True):
    item = _get(row, "item")
    if not item:
        return
    uom = uom or _barcode_uom(row) or frappe.db.get_value("Item", item, "stock_uom")
    _set(row, "uom", uom)
    _set(row, "conversion_factor", _uom_factor(item, uom))
    _set(row, "item_variant", None)
    _set(row, "batch", None)
    _set(row, "barcode", barcode or _main_barcode(item))
    _set(row, "vat_rate", _vat_rate_of_item(doc, item))
    if not _get(row, "qty"):
        _set(row, "qty", 1)
    _fill_price(doc, row, throw=throw)


def _recalc_row_and_totals(doc, row):
    card = _get(doc, "discount_card")
    percent = float(frappe.db.get_value("Discount Card", card, "current_percent") or 0) if card else 0
    _set(row, "discount_percent", percent)
    _recalc_row_by_percent(row)
    _recalc_totals(doc)


@on_change(DOCTYPE, "inventory.item")
def on_change_item(doc, row=None):
    if row is None:
        return
    _fill_row_by_item(doc, row)
    _recalc_row_and_totals(doc, row)


@on_change(DOCTYPE, "inventory.barcode")
def on_change_barcode(doc, row=None):
    if row is None or not _get(row, "barcode"):
        return
    parsed = barcodes.parse_barcode(_get(row, "barcode"))
    _set(row, "item", parsed["item"])
    _set(row, "item_variant", parsed["item_variant"])
    _set(row, "uom", parsed["uom"])
    _set(row, "conversion_factor", _uom_factor(parsed["item"], parsed["uom"]))
    _set(row, "batch", parsed["batch"])
    _set(row, "vat_rate", _vat_rate_of_item(doc, parsed["item"]))
    if not _get(row, "qty"):
        _set(row, "qty", 1)
    _fill_price(doc, row, throw=True)
    _recalc_row_and_totals(doc, row)


@on_change(DOCTYPE, "inventory.uom")
def on_change_uom(doc, row=None):
    if row is None:
        return
    _set(row, "conversion_factor", _uom_factor(_get(row, "item"), _get(row, "uom")))
    _fill_price(doc, row)
    _recalc_row_by_percent(row)
    _recalc_totals(doc)


def _card_percent(doc):
    card = _get(doc, "discount_card")
    return float(frappe.db.get_value("Discount Card", card, "current_percent") or 0) if card else 0


def _has_serials(doc, row):
    index = _get(row, "idx")
    return any(str(_get(s, "inventory_row")) == str(index) for s in _get(doc, "serial_numbers", []) or [])


def _mergeable(doc, row, parsed, price):
    """А1: the scanned row is added to an existing one when item, variant, UOM and price are equal,
    the row has no serial numbers and no manual discount."""
    if (_get(row, "item"), _get(row, "item_variant") or None, _get(row, "uom")) != (
        parsed["item"], parsed["item_variant"] or None, parsed["uom"]
    ):
        return False
    if amounts.dec(_get(row, "price")) != amounts.round2(price):
        return False
    if _has_serials(doc, row):
        return False
    return amounts.dec(_get(row, "discount_percent")) == amounts.dec(_card_percent(doc))


def _append_row(doc, values):
    rows = _get(doc, "inventory", None)
    if hasattr(doc, "append") and not isinstance(doc, dict):
        return doc.append("inventory", values)
    if rows is None:
        rows = []
        _set(doc, "inventory", rows)
    rows.append(values)
    return values


def add_by_barcode(doc, code, qty=1):
    """А1: add the scanned item to «Запаси» or increase the quantity of an equal row."""
    parsed = barcodes.parse_barcode(code)
    probe = {"item": parsed["item"], "item_variant": parsed["item_variant"], "uom": parsed["uom"]}
    price = pricing_adapter.get_price(
        _get(doc, "price_type"), parsed["item"], parsed["item_variant"], parsed["uom"],
        _get(doc, "posting_date") or nowdate(),
    )
    if price is None:
        frappe.throw(NO_PRICE.format(_item_title(parsed["item"]), _price_type_title(_get(doc, "price_type"))))
    quantity = float(parsed["qty"]) if parsed["weighed"] else float(qty)
    for row in _get(doc, "inventory", []) or []:
        if _mergeable(doc, row, probe, price):
            _set(row, "qty", float(amounts.dec(_get(row, "qty")) + amounts.dec(quantity)))
            _recalc_row_by_percent(row)
            _recalc_totals(doc)
            return row
    row = _append_row(
        doc,
        {
            "item": parsed["item"],
            "item_variant": parsed["item_variant"],
            "uom": parsed["uom"],
            "conversion_factor": _uom_factor(parsed["item"], parsed["uom"]),
            "batch": parsed["batch"],
            "barcode": str(code).strip(),
            "qty": quantity,
            "price": float(amounts.round2(price)),
            "vat_rate": _vat_rate_of_item(doc, parsed["item"]),
        },
    )
    _recalc_row_and_totals(doc, row)
    _renumber(doc)
    return row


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


# ---------------------------------------------------------------- «Оплата», cash received, change (ROZ-075)

CASH = "cash"
CARD = "card"
PAYMENT_EDITED = "_payment_edited"  # the cashier changed an amount by hand: the first cash row stops following the total
CASH_RECEIVED_EDITED = "_cash_received_edited"  # `cash_received` was typed: it stops following the cash payment


def _payments(doc):
    return _get(doc, "payments", None) or []


def _remove_row(doc, row):
    if hasattr(doc, "remove") and not isinstance(doc, dict):
        doc.remove(row)
    else:
        _get(doc, "payments", []).remove(row)


def _dec(value):
    return amounts.dec(value)


def _remaining(doc, exclude=None):
    """Amount left to pay: document amount minus the other payments."""
    others = sum((_dec(_get(p, "amount")) for p in _payments(doc) if p is not exclude), _dec(0))
    return amounts.round2(_dec(_get(doc, "document_amount")) - others)


def _cash_payment(doc):
    return amounts.round2(sum((_dec(_get(p, "amount")) for p in _payments(doc) if _get(p, "payment_kind") == CASH), _dec(0)))


def _recalc_change(doc):
    cash = _cash_payment(doc)
    if not _get(doc, CASH_RECEIVED_EDITED):
        _set(doc, "cash_received", float(cash))
    received = amounts.round2(_dec(_get(doc, "cash_received")))
    _set(doc, "change", float(max(_dec(0), received - cash)))


def _recalc_payments(doc):
    """Item 5-6 and 3: the first cash row follows the total until it is edited; a card never exceeds the remainder."""
    rows = _payments(doc)
    if rows and not _get(doc, PAYMENT_EDITED) and len(rows) == 1 and _get(rows[0], "payment_kind") == CASH:
        _set(rows[0], "amount", float(max(_dec(0), _remaining(doc, rows[0]))))
    for row in rows:
        if _get(row, "payment_kind") == CARD:
            limit = max(_dec(0), _remaining(doc, row))
            if _dec(_get(row, "amount")) > limit:
                _set(row, "amount", float(limit))
    _recalc_change(doc)


@on_change(DOCTYPE, "payments.payment_kind")
def on_change_payment_kind(doc, row=None):
    if row is None:
        return
    kind = _get(row, "payment_kind")
    others = [p for p in _payments(doc) if p is not row]
    if not kind:
        kind = CARD if any(_get(p, "payment_kind") == CASH for p in others) else CASH
        _set(row, "payment_kind", kind)
    existing = next((p for p in others if _get(p, "payment_kind") == kind), None)
    if existing is not None:
        # one row per kind: the repeated choice replaces the amount of the existing row
        _remove_row(doc, row)
        row = existing
    _set(row, "amount", float(max(_dec(0), _remaining(doc, row))))
    if kind == CARD and not _get(doc, "acquiring_contract"):
        register = _get(doc, "pos_register")
        contract = frappe.db.get_value("POS Register", register, "acquiring_contract") if register else None
        _set(doc, "acquiring_contract", contract)
    _recalc_change(doc)


@on_change(DOCTYPE, "payments.amount")
def on_change_payment_amount(doc, row=None):
    if row is None:
        return
    _set(doc, PAYMENT_EDITED, True)
    if _get(row, "payment_kind") == CARD:
        limit = max(_dec(0), _remaining(doc, row))
        if _dec(_get(row, "amount")) > limit:
            _set(row, "amount", float(limit))
    _recalc_change(doc)


@on_change(DOCTYPE, "cash_received")
def on_change_cash_received(doc, row=None):
    """A value below the cash payment is kept; the check is ROZ-079."""
    _set(doc, CASH_RECEIVED_EDITED, True)
    _recalc_change(doc)
