# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Return: header behaviour — warehouse, department, currency and rate, VAT, return to the order, business
line, reason, responsible, author, totals (PRD-111).

Source of truth: docs/продажі/повернення-від-покупця.md (sections «Підсумки документа», «Поведінка полів › Шапка»).
Number, date, parties and base shipment are in `customer_return_header_form.py` (PRD-110); the amounts of a row are
counted by A2 of `customer_order/pricing.py` (PRD-023). The values pulled from the base shipment are never overwritten here.
"""

import frappe
from frappe import _

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_create, totals
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_return.customer_return_registry import save_check

DOCTYPE = "Customer Return"
TABLE = "inventory"
COMMISSION = "from_commission_agent"
WAREHOUSE_TYPES = ["warehouse", "retail_store"]
RETURN_REASON_LENGTH = 250


def _setting(fieldname):
    """A constant of BeeOne Settings; None when the setting does not exist."""
    from beeone_app.company.settings import get_setting

    try:
        return get_setting(fieldname)
    except Exception:
        return None


def _rows(doc):
    return list(pricing._get(doc, TABLE, []) or [])


def _date(doc):
    return str(pricing._get(doc, "posting_date") or frappe.utils.today())[:10]


def _employee():
    return frappe.db.get_value(
        "Employee", {"user": frappe.session.user, "state": ["!=", "dismissed"], "deletion_mark": 0}, "name"
    )


def _exempt_vat_rate():
    """The rate «Без ПДВ» (created when the database has none yet)."""
    name = frappe.db.get_value("VAT Rate", {"vat_kind": "exempt"}, "name")
    if name:
        return name
    created = frappe.get_doc({"doctype": "VAT Rate", "vat_name": "Без ПДВ", "vat_kind": "exempt", "rate": 0})
    created.insert(ignore_permissions=True)
    return created.name


def _zero_vat_rate():
    """The rate «0 %» for the export."""
    name = frappe.db.get_value("VAT Rate", {"vat_kind": "taxable", "rate": 0}, "name")
    if name:
        return name
    created = frappe.get_doc({"doctype": "VAT Rate", "vat_name": "0 %", "vat_kind": "taxable", "rate": 0})
    created.insert(ignore_permissions=True)
    return created.name


def _recalc_rows(doc):
    """A2 for every row (the VAT part reads `amount_includes_vat`); the totals are counted by `@totals`."""
    for row in _rows(doc):
        pricing.recalc_row(doc, row)


def _shipment_values(doc):
    name = pricing._get(doc, "base_shipment")
    if not name:
        return None
    return frappe.db.get_value("Sales Shipment", name, ["vat_taxation", "amount_includes_vat"], as_dict=True)


# ---------------------------------------------------------------- on create


@on_create(DOCTYPE)
def on_create_header2(doc):
    """Values already pulled from a base shipment stay; the rest comes from the user's defaults."""
    defaults = (
        frappe.db.get_value("User Default", {"user": frappe.session.user}, ["warehouse", "department"], as_dict=True)
        or {}
    )
    if not pricing._get(doc, "warehouse"):
        pricing._set(doc, "warehouse", defaults.get("warehouse") or _setting("default_warehouse"))
    if not pricing._get(doc, "department"):
        pricing._set(doc, "department", defaults.get("department") or _setting("default_department"))
    if not pricing._get(doc, "business_line"):
        pricing._set(doc, "business_line", _setting("default_business_line"))
    if not pricing._get(doc, "responsible"):
        pricing._set(doc, "responsible", _employee())
    if not pricing._get(doc, "currency"):
        pricing._set(doc, "currency", _setting("accounting_currency"))
        pricing._set(doc, "exchange_rate", 1)
        pricing._set(doc, "exchange_multiplicity", 1)
    pricing._set(doc, "restore_order_balance", pricing._get(doc, "restore_order_balance") or 0)


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "warehouse")
def on_change_warehouse(doc, row=None):
    warehouse = pricing._get(doc, "warehouse")
    for line in _rows(doc):
        bin_ = pricing._get(line, "bin")
        if bin_ and frappe.db.get_value("Storage Bin", bin_, "warehouse") != warehouse:
            pricing._set(line, "bin", None)


@on_change(DOCTYPE, "currency")
def on_change_currency_header2(doc, row=None):
    """The rate and the multiplicity go to the date of the document; the amounts stay until the user agrees to reprice."""
    old_rate = pricing._dec(pricing._get(doc, "exchange_rate", 1)) or pricing.Decimal(1)
    old_multiplicity = pricing._dec(pricing._get(doc, "exchange_multiplicity", 1)) or pricing.Decimal(1)
    new_rate, new_multiplicity = pricing._currency_rate(pricing._get(doc, "currency"), _date(doc))
    if _rows(doc):
        confirm("Валюту змінено. Перерахувати ціни?")
    pricing._set(doc, "exchange_rate", float(new_rate))
    pricing._set(doc, "exchange_multiplicity", int(new_multiplicity))
    ratio = (old_rate / old_multiplicity) / (new_rate / new_multiplicity)
    for line in _rows(doc):
        price = pricing._round2(pricing._dec(pricing._get(line, "price")) * ratio)
        pricing._set(line, "price", float(price))
        pricing.recalc_row(doc, line)


@on_change(DOCTYPE, "exchange_rate")
def on_change_exchange_rate(doc, row=None):
    """A change of the rate does not change the amounts of the document."""


@on_change(DOCTYPE, "exchange_multiplicity")
def on_change_exchange_multiplicity(doc, row=None):
    """A change of the multiplicity does not change the amounts of the document."""


@on_change(DOCTYPE, "amount_includes_vat")
def on_change_amount_includes_vat(doc, row=None):
    _recalc_rows(doc)


@on_change(DOCTYPE, "vat_taxation")
def on_change_vat_taxation(doc, row=None):
    taxation = pricing._get(doc, "vat_taxation")
    if taxation == "not_taxable":
        rate = _exempt_vat_rate()
    elif taxation == "export":
        rate = _zero_vat_rate()
    else:
        rate = None
    for line in _rows(doc):
        if rate:
            pricing._set(line, "vat_rate", rate)
        else:
            item_rate = frappe.db.get_value("Item", pricing._get(line, "item"), "vat_rate")
            if item_rate:
                pricing._set(line, "vat_rate", item_rate)
    _recalc_rows(doc)


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "warehouse", message="Структурна одиниця „{значення}“ не є складом")
def warehouse_choice(doc, row=None):
    return {"unit_type": ["in", WAREHOUSE_TYPES], "deletion_mark": 0}


@choice(DOCTYPE, "department", message="Структурна одиниця „{значення}“ не є підрозділом")
def department_choice(doc, row=None):
    return {"unit_type": "department", "deletion_mark": 0}


@choice(DOCTYPE, "business_line")
def business_line_choice(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "responsible")
def responsible_choice(doc, row=None):
    filters = {"state": ["!=", "dismissed"]}
    if doc.get("organization"):
        filters["organization"] = doc.get("organization")
    return filters


# ---------------------------------------------------------------- visibility


def _several(doctype, filters):
    return frappe.db.count(doctype, filters) > 1


def hidden_fields(doc):
    """Header fields hidden by the functional options and the number of records (the VAT column by `vat_taxation`)."""
    hidden = set()
    if not _several("Business Unit", {"unit_type": ["in", WAREHOUSE_TYPES], "is_group": 0, "deletion_mark": 0}):
        hidden.add("warehouse")
    if not _several("Business Unit", {"unit_type": "department", "is_group": 0, "deletion_mark": 0}):
        hidden.add("department")
    if not _setting("use_multi_currency"):
        hidden.update(("currency", "exchange_rate", "exchange_multiplicity"))
    if not _several("Business Line", {"deletion_mark": 0}):
        hidden.add("business_line")
    if not any(pricing._get(row, "row_order") for row in _rows(doc)):
        hidden.add("restore_order_balance")
    if pricing._get(doc, "vat_taxation") == "not_taxable":
        hidden.add("vat_amount")
    return hidden


def read_only_fields(doc):
    """VAT fields come from the base shipment; the author and the sums are never typed."""
    fields = {"owner", "document_amount", "vat_amount"}
    if pricing._get(doc, "base_shipment"):
        fields.update(("vat_taxation", "amount_includes_vat"))
    return fields


# ---------------------------------------------------------------- totals


@totals(DOCTYPE)
def calc_customer_return_totals(doc):
    rows = _rows(doc)

    def total(field):
        return float(sum((pricing._dec(pricing._get(row, field)) for row in rows), pricing.Decimal(0)))

    pricing._set(doc, "document_amount", total("total"))
    pricing._set(doc, "vat_amount", total("vat_amount"))


# ---------------------------------------------------------------- server checks


def _check_unit(doc, fieldname, allowed, message):
    unit = doc.get(fieldname)
    if not unit:
        return
    unit_type, title = frappe.db.get_value("Business Unit", unit, ["unit_type", "title"])
    if unit_type not in allowed:
        frappe.throw(_(message).format(title or unit), frappe.ValidationError)


@save_check
def check_header2(doc):
    for fieldname, label in (
        ("warehouse", "Склад"),
        ("department", "Підрозділ"),
        ("currency", "Валюта"),
        ("business_line", "Напрям діяльності"),
    ):
        if not doc.get(fieldname):
            frappe.throw(_("Не заповнено поле „{0}“").format(_(label)), frappe.MandatoryError)
    _check_unit(doc, "warehouse", WAREHOUSE_TYPES, "Структурна одиниця „{0}“ не є складом")
    _check_unit(doc, "department", ("department",), "Структурна одиниця „{0}“ не є підрозділом")
    if not (doc.get("exchange_rate") or 0) > 0 or not (doc.get("exchange_multiplicity") or 0) > 0:
        frappe.throw(_("Курс має бути більшим за нуль"), frappe.ValidationError)
    if len(doc.get("return_reason") or "") > RETURN_REASON_LENGTH:
        frappe.throw(_("Причина повернення має бути не довшою за {0} символів").format(RETURN_REASON_LENGTH))
    _check_vat_from_base(doc)
    _check_owner(doc)
    _check_totals(doc)


def _check_vat_from_base(doc):
    """With a base shipment the VAT fields are read-only: a changed value is rejected."""
    if doc.get("operation_kind") == COMMISSION:
        return
    shipment = _shipment_values(doc)
    if not shipment:
        return
    if doc.get("vat_taxation") != shipment.vat_taxation or bool(doc.get("amount_includes_vat")) != bool(
        shipment.amount_includes_vat
    ):
        frappe.throw(
            _("Оподаткування ПДВ і ознака „Ціна включає ПДВ“ беруться з підстави і не змінюються"),
            frappe.ValidationError,
        )


def _check_owner(doc):
    if doc.is_new() or not doc.get("name"):
        return
    stored = frappe.db.get_value(DOCTYPE, doc.name, "owner")
    if stored and doc.get("owner") != stored:
        frappe.throw(_("Автора документа змінити не можна"), frappe.ValidationError)


def _check_totals(doc):
    """The sums equal the sums of the rows (the `@totals` handler runs before the checks)."""
    rows = _rows(doc)
    for field, source in (("document_amount", "total"), ("vat_amount", "vat_amount")):
        expected = sum((pricing._dec(pricing._get(row, source)) for row in rows), pricing.Decimal(0))
        if pricing._round2(pricing._dec(doc.get(field))) != pricing._round2(expected):
            frappe.throw(_("Підсумки документа не збігаються із сумами рядків"), frappe.ValidationError)
