# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Packaging Return: «При створенні», «При зміні», choices and the command «Заповнити залишками» (VZR-033).

Source of truth: docs/взаєморозрахунки/повернення-тари.md (section «Поведінка полів», algorithm A1).
The amounts (A1) and the checks are in packaging_return.py.
"""

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_create
from beeone_app.settlements import packaging
from beeone_app.settlements.doctype.packaging_return.packaging_return import (
    direction_of,
    recalc_amounts,
)

DOCTYPE = "Packaging Return"
TABLE = "packaging"
CONFIRM_KIND = "Таблична частина „Тара“ буде очищена. Продовжити?"
WAREHOUSE_TYPES = ["warehouse", "retail_store"]


def _get(doc, key, default=None):
    value = doc.get(key) if hasattr(doc, "get") else getattr(doc, key, None)
    return default if value is None else value


def _set(doc, key, value):
    if hasattr(doc, "set"):
        doc.set(key, value)
    else:
        setattr(doc, key, value)


def _rows(doc):
    return _get(doc, TABLE, []) or []


def _user_organization():
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    from beeone_app.company.settings import single_value

    return single_value("organization")


def _main_warehouse():
    from beeone_app.company.settings import single_value

    return single_value("warehouse")


def _has_field(doctype, fieldname):
    return frappe.get_meta(doctype).has_field(fieldname)


def _warehouse_fits(warehouse, organization):
    if not (warehouse and organization and _has_field("Business Unit", "organization")):
        return True
    owner = frappe.db.get_value("Business Unit", warehouse, "organization")
    return not owner or owner == organization


def _balance_rows(doc, **extra):
    """The register balance by (counterparty, contract, item) in the direction of the kind, only positive ones."""
    if not _get(doc, "counterparty"):
        return []
    filters = {"direction": direction_of(_get(doc, "operation_kind")), "counterparty": doc.counterparty}
    if _get(doc, "organization"):
        filters["organization"] = doc.organization
    filters.update(extra)
    rows = packaging.balances(at=_get(doc, "posting_date"), filters=filters, group_by=["contract", "item"])
    return [row for row in rows if flt(row.get("quantity"), 3) > 0]


def _counterparties_with_balance(doc):
    filters = {"direction": direction_of(_get(doc, "operation_kind"))}
    if _get(doc, "organization"):
        filters["organization"] = doc.organization
    rows = packaging.balances(at=_get(doc, "posting_date"), filters=filters, group_by=["counterparty"])
    return [row.get("counterparty") for row in rows if flt(row.get("quantity"), 3) > 0]


def _single_contract(doc):
    """The only contract of the counterparty (and the organization) with packaging left in the direction."""
    contracts = {row.get("contract") for row in _balance_rows(doc) if row.get("contract")}
    return contracts.pop() if len(contracts) == 1 else None


def _recalc(doc):
    recalc_amounts(doc)


# ---------------------------------------------------------------- on create


@on_create(DOCTYPE)
def on_create_packaging_return(doc):
    _set(doc, "posting_date", frappe.utils.nowdate())
    _set(doc, "posting_time", frappe.utils.nowtime())
    _set(doc, "operation_kind", "from_customer")
    if not _get(doc, "organization"):
        _set(doc, "organization", _user_organization())
    if not _get(doc, "warehouse"):
        _set(doc, "warehouse", _main_warehouse())
    _set(doc, "total_amount", 0)


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    _recalc(doc)


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    if _rows(doc):
        confirm(CONFIRM_KIND)
    _set(doc, TABLE, [])
    _set(doc, "total_amount", 0)
    counterparty = _get(doc, "counterparty")
    if counterparty and counterparty not in _counterparties_with_balance(doc):
        _set(doc, "counterparty", None)
        _set(doc, "contract", None)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    organization = _get(doc, "organization")
    if not _warehouse_fits(_get(doc, "warehouse"), organization):
        _set(doc, "warehouse", None)
    contract = _get(doc, "contract")
    if contract and organization:
        owner = frappe.db.get_value("Counterparty Contract", contract, "organization")
        if owner and owner != organization:
            _set(doc, "contract", None)
    _recalc(doc)


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    contract = _get(doc, "contract")
    if contract and frappe.db.get_value("Counterparty Contract", contract, "counterparty") != _get(doc, "counterparty"):
        _set(doc, "contract", None)
    if not _get(doc, "contract"):
        _set(doc, "contract", _single_contract(doc))
    _recalc(doc)


@on_change(DOCTYPE, "contract")
def on_change_contract(doc, row=None):
    _recalc(doc)


@on_change(DOCTYPE, "packaging.item")
def on_change_item(doc, row=None):
    if row is not None and _get(row, "item") and not flt(_get(row, "quantity")):
        _set(row, "quantity", 1)
    _recalc(doc)


@on_change(DOCTYPE, "packaging.quantity")
def on_change_quantity(doc, row=None):
    _recalc(doc)


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "counterparty")
def counterparty_choice(doc, row=None):
    return {"deletion_mark": 0, "is_group": 0, "name": ["in", _counterparties_with_balance(doc) or [""]]}


@choice(DOCTYPE, "contract")
def contract_choice(doc, row=None):
    filters = {"deletion_mark": 0, "counterparty": _get(doc, "counterparty") or ""}
    if _get(doc, "organization"):
        filters["organization"] = doc.organization
    return filters


@choice(DOCTYPE, "warehouse")
def warehouse_choice(doc, row=None):
    filters = {"unit_type": ["in", WAREHOUSE_TYPES], "is_group": 0, "deletion_mark": 0}
    if _get(doc, "organization") and _has_field("Business Unit", "organization"):
        filters["organization"] = doc.organization
    return filters


@choice(DOCTYPE, "packaging.item")
def item_choice(doc, row=None):
    items = {r.get("item") for r in _balance_rows(doc, **({"contract": doc.contract} if _get(doc, "contract") else {}))}
    return {"is_returnable_packaging": 1, "item_type": "stock", "is_group": 0, "name": ["in", list(items) or [""]]}


# ---------------------------------------------------------------- command


def _document(doc):
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    if isinstance(doc, dict):
        doc = frappe.get_doc(doc)
    return doc


@frappe.whitelist()
def fill_balances(doc):
    """«Заповнити залишками»: a row for all the packaging of the counterparty in the direction of the kind."""
    doc = _document(doc)
    if not _get(doc, "counterparty"):
        frappe.throw(_("Вкажіть контрагента"), frappe.ValidationError)
    doc.set(TABLE, [])
    quantities = {}
    for row in _balance_rows(doc, **({"contract": doc.contract} if _get(doc, "contract") else {})):
        quantities[row.get("item")] = quantities.get(row.get("item"), 0.0) + flt(row.get("quantity"), 3)
    for item, quantity in quantities.items():
        doc.append(TABLE, {"item": item, "quantity": quantity})
    recalc_amounts(doc)
    return doc.as_dict()
