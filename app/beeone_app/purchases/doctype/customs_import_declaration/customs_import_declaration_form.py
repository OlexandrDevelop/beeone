# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Customs Import Declaration: filling, «При зміні», duty and VAT (А1) and «Заповнити за накладними» (ZAK-044).

Source of truth: docs/закупівлі/митна-декларація-імпорт.md («Поведінка полів», «Підсумки документа», А1).
The customs value of a row is the amount of the receipt row × the NBU rate on the date of the declaration; the duty and the
VAT are counted from it (А1), both can be corrected by hand (the amounts of the declaration): a manual duty recounts the VAT,
a manual VAT is kept.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_create, totals
from beeone_app.purchases import form_common as common
from beeone_app.purchases import pricing

DOCTYPE = "Customs Import Declaration"
RECEIPT = "Purchase Receipt"
_get = pricing._get
_set = pricing._set
_dec = pricing._dec
HUNDRED = Decimal(100)


def _round2(value) -> Decimal:
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _rows(doc):
    return list(_get(doc, "goods", []) or [])


def _clear_rows(doc):
    if isinstance(doc, dict):
        doc["goods"] = []
    else:
        doc.set("goods", [])


# ---------------------------------------------------------------- А1


def count_duty(row):
    """`duty_amount = round(customs_value × duty_rate / 100, 2)`."""
    _set(row, "duty_amount", float(_round2(_dec(_get(row, "customs_value")) * _dec(_get(row, "duty_rate")) / HUNDRED)))


def count_vat(row):
    """`vat_amount = round((customs_value + duty_amount + excise_amount) × p / 100, 2)`, p — the percent of the VAT rate of the
    row (ПКУ ст. 190.1: the excise of the import is in the base; the customs fees are not)."""
    percent = pricing._vat_rate(row)
    base = _dec(_get(row, "customs_value")) + _dec(_get(row, "duty_amount")) + _dec(_get(row, "excise_amount"))
    _set(row, "vat_amount", float(_round2(base * percent / HUNDRED)))


def recount_row(row):
    count_duty(row)
    count_vat(row)


def recalc_totals(doc):
    rows = _rows(doc)
    _set(doc, "duty_total", float(sum((_dec(_get(row, "duty_amount")) for row in rows), Decimal(0))))
    _set(doc, "excise_total", float(sum((_dec(_get(row, "excise_amount")) for row in rows), Decimal(0))))
    _set(doc, "fee_total", float(sum((_dec(_get(row, "fee_amount")) for row in rows), Decimal(0))))
    _set(doc, "vat_total", float(sum((_dec(_get(row, "vat_amount")) for row in rows), Decimal(0))))


@totals(DOCTYPE)
def calc_totals(doc):
    recalc_totals(doc)


# ---------------------------------------------------------------- creation


def default_organization():
    from beeone_app.company.doctype.cash_box.cash_box_form import default_organization as main_organization

    return main_organization()


def last_customs(organization):
    """The customs office of the last declaration of the organization."""
    if not organization:
        return None
    return frappe.db.get_value(DOCTYPE, {"organization": organization, "customs": ["is", "set"]}, "customs", order_by="creation desc")


def customs_contract(organization, customs):
    """The only contract of the customs office (kind «Інше») with the organization, else None."""
    if not organization or not customs:
        return None
    found = frappe.get_all(
        "Counterparty Contract",
        filters={"organization": organization, "counterparty": customs, "contract_kind": "other", "deletion_mark": 0},
        pluck="name",
        limit=2,
        ignore_permissions=True,
    )
    return found[0] if len(found) == 1 else None


def _fill_customs(doc):
    if not _get(doc, "customs"):
        _set(doc, "customs", last_customs(_get(doc, "organization")))
    _fill_contract(doc)


def _fill_contract(doc):
    contract = customs_contract(_get(doc, "organization"), _get(doc, "customs"))
    if contract:
        _set(doc, "customs_contract", contract)


@on_create(DOCTYPE)
def on_create_declaration(doc):
    if not _get(doc, "organization"):
        _set(doc, "organization", default_organization())
    _fill_customs(doc)


# ---------------------------------------------------------------- header


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    _clear_rows(doc)
    _set(doc, "customs", last_customs(_get(doc, "organization")))
    _set(doc, "customs_contract", None)
    _fill_contract(doc)
    recalc_totals(doc)


@on_change(DOCTYPE, "supplier")
def on_change_supplier(doc, row=None):
    if _rows(doc):
        confirm("Змінився постачальник. Табличну частину буде очищено. Продовжити?", key="clear_goods")
        _clear_rows(doc)
    recalc_totals(doc)


@on_change(DOCTYPE, "customs")
def on_change_customs(doc, row=None):
    contract = _get(doc, "customs_contract")
    if contract and frappe.db.get_value("Counterparty Contract", contract, "counterparty") != _get(doc, "customs"):
        _set(doc, "customs_contract", None)
    _fill_contract(doc)


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    """The rate of the NBU depends on the date: the rows are not recounted, the customs value comes from the declaration."""


# ---------------------------------------------------------------- rows


def _receipt_rows(receipt):
    return list(frappe.get_all(
        "Purchase Receipt Item",
        filters={"parent": receipt, "parenttype": RECEIPT},
        fields=["name", "item", "qty", "conversion_factor", "amount", "vat_amount"],
        order_by="idx asc",
    ))


def _item_values(item):
    """(customs code, VAT rate) of the item."""
    code_link, vat_rate = frappe.db.get_value("Item", item, ["customs_code", "vat_rate"]) or (None, None)
    code = frappe.db.get_value("Customs Code", code_link, "customs_code") if code_link else None
    return code, vat_rate


def customs_value_of(receipt, amount, date) -> Decimal:
    """The amount of the receipt row in the currency of the receipt × the NBU rate on the date of the declaration."""
    currency = frappe.db.get_value(RECEIPT, receipt, "currency")
    rate, multiplicity = pricing.sales_pricing._currency_rate(currency, date) if currency else (Decimal(1), 1)
    return _round2(_dec(amount) * _dec(rate) / (_dec(multiplicity) or Decimal(1)))


def fill_row(doc, row, receipt_row=None):
    """The code of the customs and the VAT rate come from the item, the customs value from the receipt row."""
    item = _get(row, "item")
    if not item:
        return
    code, vat_rate = _item_values(item)
    _set(row, "customs_code", code)
    _set(row, "vat_rate", vat_rate)
    if receipt_row is not None:
        _set(row, "warehouse", frappe.db.get_value(RECEIPT, _get(row, "purchase_receipt"), "warehouse"))
        _set(row, "quantity", float(_dec(receipt_row.qty) * (_dec(receipt_row.conversion_factor) or Decimal(1))))
        amount = _dec(receipt_row.amount)
        if frappe.db.get_value(RECEIPT, _get(row, "purchase_receipt"), "amount_includes_vat"):
            amount -= _dec(receipt_row.vat_amount)
        _set(row, "customs_value", float(customs_value_of(_get(row, "purchase_receipt"), amount, pricing._date(doc))))
    _set(row, "duty_rate", _get(row, "duty_rate") or 0)
    recount_row(row)


@on_change(DOCTYPE, "goods.purchase_receipt")
def on_change_receipt(doc, row=None):
    """The receipt gives the supplier; an item that is not in the receipt is cleared."""
    if row is None:
        return
    receipt = _get(row, "purchase_receipt")
    if receipt and not _get(doc, "supplier"):
        _set(doc, "supplier", frappe.db.get_value(RECEIPT, receipt, "counterparty"))
    item = _get(row, "item")
    if item and receipt and not frappe.db.exists("Purchase Receipt Item", {"parent": receipt, "item": item}):
        _set(row, "item", None)
        _set(row, "warehouse", None)
        _set(row, "customs_code", None)
        _set(row, "vat_rate", None)


@on_change(DOCTYPE, "goods.item")
def on_change_item(doc, row=None):
    if row is None:
        return
    receipt = _get(row, "purchase_receipt")
    found = None
    if receipt:
        found = next((r for r in _receipt_rows(receipt) if r.item == _get(row, "item")), None)
    fill_row(doc, row, found)
    recalc_totals(doc)


@on_change(DOCTYPE, "goods.customs_value")
def on_change_customs_value(doc, row=None):
    if row is not None:
        recount_row(row)
    recalc_totals(doc)


@on_change(DOCTYPE, "goods.duty_rate")
def on_change_duty_rate(doc, row=None):
    if row is not None:
        recount_row(row)
    recalc_totals(doc)


@on_change(DOCTYPE, "goods.duty_amount")
def on_change_duty_amount(doc, row=None):
    """A manual duty (the amount of the declaration) recounts the VAT."""
    if row is not None:
        count_vat(row)
    recalc_totals(doc)


@on_change(DOCTYPE, "goods.excise_amount")
def on_change_excise_amount(doc, row=None):
    """The excise of the import is in the VAT base (T-2821)."""
    if row is not None:
        count_vat(row)
    recalc_totals(doc)


@on_change(DOCTYPE, "goods.fee_amount")
def on_change_fee_amount(doc, row=None):
    recalc_totals(doc)


@on_change(DOCTYPE, "goods.vat_rate")
def on_change_vat_rate(doc, row=None):
    if row is not None:
        count_vat(row)
    recalc_totals(doc)


@on_change(DOCTYPE, "goods.vat_amount")
def on_change_vat_amount(doc, row=None):
    """A manual VAT is kept; only the totals follow."""
    recalc_totals(doc)


# ---------------------------------------------------------------- «Заповнити за накладними»


def declared_quantities(exclude=None) -> dict:
    """{(receipt, item): quantity} already in the declarations that are not canceled."""
    rows = frappe.db.sql(
        "select g.`purchase_receipt`, g.`item`, sum(g.`quantity`) from `tabCustoms Import Declaration Item` g "
        "join `tabCustoms Import Declaration` d on d.`name` = g.`parent` "
        "where d.`docstatus` < 2 and d.`name` != %s group by g.`purchase_receipt`, g.`item`",
        (exclude or "",),
    )
    return {(receipt, item): _dec(qty) for receipt, item, qty in rows}


def available_receipts(organization, supplier, date=None):
    """The posted receipts of the supplier of the organization (not later than the date)."""
    filters = {"organization": organization, "counterparty": supplier, "docstatus": 1}
    if date:
        filters["posting_date"] = ["<=", str(date)[:10]]
    return frappe.get_all(RECEIPT, filters=filters, pluck="name", order_by="posting_date asc, posting_time asc, name asc")


@frappe.whitelist()
def fill_from_receipts(organization, supplier, posting_date=None, receipts=None, declaration=None):
    """The rows of «Товари» for the chosen posted receipts of the supplier (all not yet declared ones when none is chosen).

    A receipt row is taken for its quantity not covered by other declarations; the customs value is counted at the rate
    of the NBU on `posting_date`. Returns the list of row dicts: the form puts them into the table.
    """
    if isinstance(receipts, str):
        receipts = frappe.parse_json(receipts)
    allowed = available_receipts(organization, supplier, posting_date)
    chosen = [name for name in (receipts or allowed) if name in allowed]
    if receipts and len(chosen) != len(receipts):
        frappe.throw("Оберіть проведені накладні постачальника організації")
    date = str(posting_date or frappe.utils.today())[:10]
    done = declared_quantities(declaration)
    result = []
    for receipt in chosen:
        for source in _receipt_rows(receipt):
            if not source.item:
                continue
            left = _dec(source.qty) * (_dec(source.conversion_factor) or Decimal(1)) - done.get((receipt, source.item), Decimal(0))
            if left <= 0:
                continue
            row = {"purchase_receipt": receipt, "item": source.item}
            fill_row({"posting_date": date}, row, source)
            row["quantity"] = float(min(left, _dec(row["quantity"])))
            result.append(row)
    return result


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "organization")
def organization_choice(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "supplier", message="Контрагент „{значення}“ не підходить для цього документа")
def supplier_choice(doc, row=None):
    return {"is_group": 0, "deletion_mark": 0, "is_supplier": 1, "edrpou": ["is", "not set"]}


@choice(DOCTYPE, "customs")
def customs_choice(doc, row=None):
    return {"is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "customs_contract", message="Договір „{значення}“ не належить митниці")
def customs_contract_choice(doc, row=None):
    return {
        "counterparty": _get(doc, "customs") or "",
        "organization": _get(doc, "organization") or "",
        "contract_kind": "other",
        "deletion_mark": 0,
    }


@choice(DOCTYPE, "goods.purchase_receipt")
def receipt_choice(doc, row=None):
    return {
        "organization": _get(doc, "organization") or "",
        "counterparty": _get(doc, "supplier") or "",
        "docstatus": 1,
    }


@choice(DOCTYPE, "goods.warehouse")
def warehouse_choice(doc, row=None):
    receipt = _get(row, "purchase_receipt") if row is not None else None
    warehouse = frappe.db.get_value(RECEIPT, receipt, "warehouse") if receipt else None
    return {"name": warehouse} if warehouse else {}


@choice(DOCTYPE, "goods.item")
def item_choice(doc, row=None):
    receipt = _get(row, "purchase_receipt") if row is not None else None
    if not receipt:
        return {}
    return {"name": ["in", [r.item for r in _receipt_rows(receipt) if r.item] or [""]]}
