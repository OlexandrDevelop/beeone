# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""POS Receipt: header behaviour (ROZ-070), «При зміні» of the «Запаси» columns and the document totals (ROZ-073),
«Оплата», cash received and change (ROZ-075), variant, batch (FIFO) and serial numbers of the rows (ROZ-076).

Source of truth: docs/роздріб/чек.md, "Поведінка полів › Шапка".
"""

import uuid

import frappe
from frappe.utils import getdate, nowdate, nowtime

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create, totals
from beeone_app.retail import amounts, barcodes, discounts, pricing_adapter, stock_adapter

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
NOT_SERIAL_ROW = "Рядок {0} не потребує серійних номерів"
SERIAL_NOT_IN_STOCK = "Серійний номер „{0}“ відсутній на складі „{1}“"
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


def _row_serials(doc, row):
    index = _get(row, "idx")
    return [s for s in _get(doc, "serial_numbers", []) or [] if str(_get(s, "inventory_row")) == str(index)]


def _trim_serials(doc, row):
    """ROZ-076: the serial numbers beyond the new quantity of the row (the last ones) are removed."""
    serials = _row_serials(doc, row)
    extra = len(serials) - int(amounts.dec(_get(row, "qty")))
    for serial in serials[len(serials) - extra:] if extra > 0 else []:
        if hasattr(doc, "remove") and not isinstance(doc, dict):
            doc.remove(serial)
        else:
            _get(doc, "serial_numbers", []).remove(serial)


@on_change(DOCTYPE, "inventory.qty")
def on_change_qty(doc, row=None):
    if row is not None:
        _trim_serials(doc, row)
        _recalc_row_by_percent(row)
        recalc_discounts(doc)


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
    if row is None:
        return
    discounts.set_manual_row_discount(
        doc, row, percent=_get(row, "discount_percent"), manager_override=bool(_get(doc, "manager_override"))
    )
    _recalc_totals(doc)


@on_change(DOCTYPE, "inventory.discount_amount")
def on_change_discount_amount(doc, row=None):
    if row is None:
        return
    discounts.set_manual_row_discount(
        doc, row, amount=_get(row, "discount_amount"), manager_override=bool(_get(doc, "manager_override"))
    )
    _recalc_totals(doc)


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


def _document_uom_of(item):
    """The unit of a POS row: the classifier unit of «Одиниця для документів» of the item (the main unit when it is empty)."""
    from beeone_app.products.platform import get_document_uom

    unit = get_document_uom(item)
    if unit["uom_doctype"] == "Item UOM":
        return frappe.db.get_value("Item UOM", unit["uom"], "uom")
    return unit["uom"]


def _fill_row_by_item(doc, row, uom=None, barcode=None, throw=True):
    item = _get(row, "item")
    if not item:
        return
    uom = uom or _barcode_uom(row) or _document_uom_of(item)
    _set(row, "uom", uom)
    _set(row, "conversion_factor", _uom_factor(item, uom))
    _set(row, "item_variant", None)
    _set(row, "batch", None)
    _set(row, "barcode", barcode or _main_barcode(item))
    _set(row, "vat_rate", _vat_rate_of_item(doc, item))
    if not _get(row, "qty"):
        _set(row, "qty", 1)
    _fill_price(doc, row, throw=throw)
    _fill_batch(doc, row)


def _fifo_batch_of(doc, item, variant):
    """ROZ-076: the oldest batch with a balance when the item keeps batch records and is written off by FIFO."""
    if not item or not frappe.db.get_value("Item", item, "use_batches"):
        return None
    if not stock_adapter.uses_fifo(item, _get(doc, "organization"), _get(doc, "posting_date") or nowdate()):
        return None
    return stock_adapter.fifo_batch(_get(doc, "warehouse"), item, variant)


def _fill_batch(doc, row):
    """The batch of the row by FIFO; without FIFO (or without a batch in stock) the cashier chooses."""
    batch = _fifo_batch_of(doc, _get(row, "item"), _get(row, "item_variant"))
    if batch:
        _set(row, "batch", batch)


def _recalc_row_and_totals(doc, row):
    discounts.mark_manual(row, False)
    recalc_discounts(doc)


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
    if not parsed["batch"]:
        _fill_batch(doc, row)
    _set(row, "vat_rate", _vat_rate_of_item(doc, parsed["item"]))
    if not _get(row, "qty"):
        _set(row, "qty", 1)
    _fill_price(doc, row, throw=True)
    _recalc_row_and_totals(doc, row)


@on_change(DOCTYPE, "inventory.item_variant")
def on_change_item_variant(doc, row=None):
    """ROZ-076: the price follows the variant (А2), the batch is cleared and filled again by FIFO."""
    if row is None:
        return
    _set(row, "batch", None)
    _fill_price(doc, row)
    _fill_batch(doc, row)
    _recalc_row_by_percent(row)
    recalc_discounts(doc)


@on_change(DOCTYPE, "inventory.uom")
def on_change_uom(doc, row=None):
    if row is None:
        return
    _set(row, "conversion_factor", _uom_factor(_get(row, "item"), _get(row, "uom")))
    _fill_price(doc, row)
    _recalc_row_by_percent(row)
    recalc_discounts(doc)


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
    return not discounts.is_manual(row)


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
            recalc_discounts(doc)
            return row
    row = _append_row(
        doc,
        {
            "item": parsed["item"],
            "item_variant": parsed["item_variant"],
            "uom": parsed["uom"],
            "conversion_factor": _uom_factor(parsed["item"], parsed["uom"]),
            "batch": parsed["batch"] or _fifo_batch_of(doc, parsed["item"], parsed["item_variant"]),
            "barcode": str(code).strip(),
            "qty": quantity,
            "price": float(amounts.round2(price)),
            "vat_rate": _vat_rate_of_item(doc, parsed["item"]),
        },
    )
    _recalc_row_and_totals(doc, row)
    _renumber(doc)
    return row


def _inventory_row(doc, number):
    for row in _get(doc, "inventory", []) or []:
        if str(_get(row, "idx")) == str(number):
            return row
    return None


def _uses_serials(row):
    item = _get(row, "item") if row is not None else None
    return bool(item and frappe.db.get_value("Item", item, "use_serial_numbers"))


def _check_serial_in_stock(doc, serial_row):
    number = _get(serial_row, "inventory_row")
    row = _inventory_row(doc, number)
    if not _uses_serials(row):
        frappe.throw(NOT_SERIAL_ROW.format(number))
    serial = _get(serial_row, "serial_number")
    if not serial:
        return
    warehouse = _get(doc, "warehouse")
    if serial not in stock_adapter.serials_in_stock(warehouse, _get(row, "item")):
        title = frappe.db.get_value("Business Unit", warehouse, "title") if warehouse else None
        frappe.throw(SERIAL_NOT_IN_STOCK.format(_serial_code(serial), title or warehouse or ""))


def _serial_code(serial):
    return frappe.db.get_value("Serial Number", serial, "code") or serial


@on_change(DOCTYPE, "serial_numbers.serial_number")
def on_change_serial_number(doc, row=None):
    if row is not None:
        _check_serial_in_stock(doc, row)


def add_serial(doc, inventory_row, code):
    """ROZ-076: a scanned serial number of the row of «Запаси» is added to «Серійні номери»."""
    row = _inventory_row(doc, inventory_row)
    if not _uses_serials(row):
        frappe.throw(NOT_SERIAL_ROW.format(inventory_row))
    serial = frappe.db.get_value("Serial Number", {"code": str(code).strip(), "item": _get(row, "item")}) or code
    values = {"inventory_row": inventory_row, "serial_number": serial}
    if hasattr(doc, "append") and not isinstance(doc, dict):
        return doc.append("serial_numbers", values)
    serials = _get(doc, "serial_numbers", None)
    if serials is None:
        serials = []
        _set(doc, "serial_numbers", serials)
    serials.append(values)
    return values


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
    """А3: percent of every non-manual row = max(automatic, card), manual rows keep theirs; then the totals (ROZ-074)."""
    discounts.recalc_discounts(doc)


def remove_inventory_row(doc, row):
    """Delete a row of «Запаси»; the discounts and totals are recomputed (ROZ-074)."""
    if hasattr(doc, "remove") and not isinstance(doc, dict):
        doc.remove(row)
    else:
        _get(doc, "inventory", []).remove(row)
    _renumber(doc)
    recalc_discounts(doc)


def apply_document_discount(doc, percent=None, amount=None, manager_override=False):
    """Discount of the whole receipt, spread over the rows (ROZ-074)."""
    discounts.apply_document_discount(doc, percent, amount, manager_override)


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


# ---------------------------------------------------------------- choices and server checks (ROZ-077)
#
# Source of truth: docs/роздріб/чек.md, "Поведінка полів › Обмеження вибору".
# Every @choice gives the filter of the form. At save the platform applies the same filter with the name of the value,
# which cannot carry the verbatim messages of the docs; so the filters answer «no restriction» while the document is
# being saved (_action is set by Frappe only in save) and `check_choices` throws the messages of the docs.

ITEM_TYPES = ("stock", "service", "bundle")
BONUS = "bonus"
REGISTER_CLOSED = "Зміну на касі „{0}“ закрито: відкрийте зміну"
NOT_CASHIER = "Користувач „{0}“ не є касиром каси „{1}“"
WAREHOUSE_MISMATCH = "Склад чека має збігатися зі складом каси"
NOT_CUSTOMER = "Контрагент „{0}“ не є покупцем"
CONTRACT_FOREIGN = "Договір „{0}“ не належить контрагенту"
CARD_INVALID = "Дисконтна картка {0} недійсна на {1}"
PRICE_TYPE_MANAGER_ONLY = "Змінювати вид цін у чеку може лише керівник"
NOT_VAT_PAYER = "Організація не платник ПДВ: оберіть „Не оподатковується ПДВ“"
ACQUIRING_FOREIGN = "Угода „{0}“ належить іншій організації"
ITEM_NOT_STOCK = "У рядку {0} номенклатура „{1}“ не запас"
UOM_FOREIGN = "У рядку {0} одиниця виміру не належить номенклатурі „{1}“"
BARCODE_FOREIGN = "Штрихкод {0} не належить номенклатурі рядка {1}"
BONUS_UNUSED = "Вид оплати „Бонуси“ не використовується"
NO_ACQUIRING = "Для оплати карткою не задано еквайрингову угоду"
SHIFT_FOREIGN = "Чек можна провести лише у відкритій зміні"


def _saving(doc):
    return bool(getattr(doc, "_action", None))


def _choice(fieldname):
    def decorator(fn):
        def wrapper(doc, row=None):
            return {} if _saving(doc) else fn(doc, row)

        wrapper.__name__ = fn.__name__
        choice(DOCTYPE, fieldname)(wrapper)
        return fn

    return decorator


def _has(doctype, fieldname):
    return frappe.get_meta(doctype).has_field(fieldname)


def _is_manager():
    return frappe.session.user == "Administrator" or MANAGER_ROLE in frappe.get_roles()


def _register_cashiers(register):
    if not register:
        return []
    return frappe.get_all(
        "POS Register Cashier", filters={"parent": register, "parenttype": "POS Register"}, pluck="user",
        ignore_permissions=True,
    )


def _cashier_registers(user):
    """Registers with an open shift where the user is a cashier."""
    registers = frappe.get_all(
        "POS Register Cashier", filters={"user": user, "parenttype": "POS Register"}, pluck="parent",
        ignore_permissions=True,
    )
    return [r for r in set(registers) if _open_shift(r)]


def _register_value(doc, field):
    register = _get(doc, "pos_register")
    return frappe.db.get_value("POS Register", register, field) if register else None


def _date_of(doc):
    return getdate(_get(doc, "posting_date") or nowdate())


def _payer_on_date(doc):
    return _policy_taxation(doc) == "taxable"


@_choice("pos_register")
def pos_register_choice(doc, row=None):
    return {"name": ["in", _cashier_registers(frappe.session.user) or [""]]}


@_choice("shift")
def shift_choice(doc, row=None):
    return {"pos_register": _get(doc, "pos_register") or "", "shift_state": "open"}


@_choice("cashier")
def cashier_choice(doc, row=None):
    return {"name": ["in", _register_cashiers(_get(doc, "pos_register")) or [""]]}


@_choice("warehouse")
def warehouse_choice(doc, row=None):
    return {"name": _register_value(doc, "warehouse") or ""}


@_choice("counterparty")
def counterparty_choice(doc, row=None):
    return {"is_customer": 1}


@_choice("contract")
def contract_choice(doc, row=None):
    return {
        "counterparty": _get(doc, "counterparty") or "",
        "organization": _get(doc, "organization") or "",
        "contract_kind": CONTRACT_KIND,
    }



@_choice("discount_card")
def discount_card_choice(doc, row=None):
    day = str(_date_of(doc))
    names = frappe.get_all(
        "Discount Card", filters={"disabled": 0}, or_filters=[["valid_until", "is", "not set"], ["valid_until", ">=", day]],
        pluck="name", ignore_permissions=True,
    )
    return {"name": ["in", names or [""]]}


@_choice("inventory.auto_discount")
def auto_discount_choice(doc, row=None):
    return {"name": ["in", [""]]}  # read-only: set by the discount engine, never picked by hand


@_choice("price_type")
def price_type_choice(doc, row=None):
    return {"for_sale": 1}


@_choice("acquiring_contract")
def acquiring_contract_choice(doc, row=None):
    return {"organization": _get(doc, "organization") or ""}


@_choice("inventory.item")
def item_choice(doc, row=None):
    filters = {"item_type": ["in", list(ITEM_TYPES)], "is_group": 0}
    if _has("Item", "deletion_mark"):
        filters["deletion_mark"] = 0
    return filters


@_choice("inventory.uom")
def uom_choice(doc, row=None):
    item = _get(row, "item") if row is not None else None
    stock_uom = frappe.db.get_value("Item", item, "stock_uom") if item else None
    names = frappe.get_all("Item UOM", filters={"item": item or ""}, pluck="uom", ignore_permissions=True)
    return {"name": ["in", [*names, stock_uom] if stock_uom else names or [""]]}


@_choice("inventory.item_variant")
def item_variant_choice(doc, row=None):
    item = _get(row, "item") if row is not None else None
    return {"item": item or "", "disabled": 0}


@_choice("inventory.batch")
def batch_choice(doc, row=None):
    item = _get(row, "item") if row is not None else None
    names = stock_adapter.batches_with_stock(_get(doc, "warehouse"), item, _get(row, "item_variant") or None)
    return {"name": ["in", names or [""]]}


@_choice("serial_numbers.inventory_row")
def serial_inventory_row_choice(doc, row=None):
    """Only the rows of «Запаси» whose item keeps serial records."""
    numbers = [_get(r, "idx") for r in _get(doc, "inventory", []) or [] if _uses_serials(r)]
    return {"idx": ["in", numbers or [0]]}


@_choice("serial_numbers.serial_number")
def serial_number_choice(doc, row=None):
    inventory = _inventory_row(doc, _get(row, "inventory_row")) if row is not None else None
    if inventory is None or not _uses_serials(inventory):
        return {"name": ["in", [""]]}
    names = stock_adapter.serials_in_stock(_get(doc, "warehouse"), _get(inventory, "item"))
    return {"item": _get(inventory, "item"), "name": ["in", names or [""]]}


def _item_uoms(item):
    uoms = frappe.get_all("Item UOM", filters={"item": item}, pluck="uom", ignore_permissions=True)
    stock_uom = frappe.db.get_value("Item", item, "stock_uom")
    barcode_uoms = frappe.get_all("Item Barcode", filters={"item": item}, pluck="uom", ignore_permissions=True)
    return {u for u in [*uoms, stock_uom, *barcode_uoms] if u}


def _check_register(doc):
    register = _get(doc, "pos_register")
    if not register:
        return
    cashier = _get(doc, "cashier")
    if cashier and cashier not in _register_cashiers(register):
        frappe.throw(NOT_CASHIER.format(cashier, _register_value(doc, "title") or register))
    if _get(doc, "receipt_status") in (None, "", "draft", "awaiting_payment") and not _open_shift(register):
        frappe.throw(REGISTER_CLOSED.format(_register_value(doc, "title") or register))
    shift = _get(doc, "shift")
    if shift and frappe.db.get_value("POS Shift", shift, "pos_register") != register:
        frappe.throw(SHIFT_FOREIGN)


def _check_warehouse(doc):
    warehouse = _get(doc, "warehouse")
    register_warehouse = _register_value(doc, "warehouse")
    if warehouse and register_warehouse and warehouse != register_warehouse:
        frappe.throw(WAREHOUSE_MISMATCH)


def _check_customer(doc):
    counterparty = _get(doc, "counterparty")
    if counterparty and not frappe.db.get_value("Counterparty", counterparty, "is_customer"):
        frappe.throw(NOT_CUSTOMER.format(frappe.db.get_value("Counterparty", counterparty, "title") or counterparty))
    contract = _get(doc, "contract")
    # an empty customer is reported by the required field, not as a contract of another counterparty
    if not contract or not counterparty:
        return
    values = frappe.db.get_value(
        "Counterparty Contract", contract, ["counterparty", "organization", "contract_kind", "contract_name"], as_dict=True
    )
    if values and (
        values.counterparty != counterparty
        or values.organization != _get(doc, "organization")
        or values.contract_kind != CONTRACT_KIND
    ):
        frappe.throw(CONTRACT_FOREIGN.format(values.contract_name or contract))


def _check_discount_card(doc):
    card = _get(doc, "discount_card")
    if not card:
        return
    values = frappe.db.get_value("Discount Card", card, ["card_code", "disabled", "valid_until"], as_dict=True)
    if not values:
        return
    day = _date_of(doc)
    if values.disabled or (values.valid_until and getdate(values.valid_until) < day):
        frappe.throw(CARD_INVALID.format(values.card_code or card, day.strftime("%d.%m.%Y")))


def _check_price_type(doc):
    price_type = _get(doc, "price_type")
    if not price_type or _is_manager():
        return
    before = doc.get_doc_before_save() if hasattr(doc, "get_doc_before_save") else None
    previous = _get(before, "price_type") if before else _register_value(doc, "price_type")
    if previous and previous != price_type:
        frappe.throw(PRICE_TYPE_MANAGER_ONLY, exc=frappe.PermissionError)


def _check_vat_taxation(doc):
    if _get(doc, "vat_taxation") == "taxable" and _get(doc, "organization") and not _payer_on_date(doc):
        frappe.throw(NOT_VAT_PAYER)


def _check_acquiring(doc):
    contract = _get(doc, "acquiring_contract")
    if contract and frappe.db.get_value("Acquiring Terminal", contract, "organization") != _get(doc, "organization"):
        frappe.throw(ACQUIRING_FOREIGN.format(frappe.db.get_value("Acquiring Terminal", contract, "title") or contract))


def _check_row(doc, row, number):
    item = _get(row, "item")
    if not item:
        return
    values = frappe.db.get_value("Item", item, ["item_type", "is_group", "item_name"], as_dict=True) or {}
    marked = _has("Item", "deletion_mark") and frappe.db.get_value("Item", item, "deletion_mark")
    if values.get("item_type") not in ITEM_TYPES or values.get("is_group") or marked:
        frappe.throw(ITEM_NOT_STOCK.format(number, values.get("item_name") or item))
    uom = _get(row, "uom")
    if uom and uom not in _item_uoms(item):
        frappe.throw(UOM_FOREIGN.format(number, values.get("item_name") or item))
    code = _get(row, "barcode")
    if code and not frappe.db.exists("Item Barcode", {"barcode": code, "item": item}):
        frappe.throw(BARCODE_FOREIGN.format(code, number))


def _check_payments(doc):
    kinds = [_get(p, "payment_kind") for p in _payments(doc)]
    if BONUS in kinds:
        frappe.throw(BONUS_UNUSED)
    if CARD in kinds and not (_get(doc, "acquiring_contract") or _register_value(doc, "acquiring_contract")):
        frappe.throw(NO_ACQUIRING)


@totals(DOCTYPE)
def check_choices(doc):
    """The server checks of the choices; they run at save only."""
    if getattr(doc, "_action", None) in (None, "cancel"):
        return
    _check_register(doc)
    _check_warehouse(doc)
    _check_customer(doc)
    _check_discount_card(doc)
    _check_price_type(doc)
    _check_vat_taxation(doc)
    _check_acquiring(doc)
    for number, row in enumerate(_get(doc, "inventory", []) or [], start=1):
        _check_row(doc, row, number)
    _check_payments(doc)
