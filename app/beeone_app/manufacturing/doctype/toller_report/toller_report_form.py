# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Toller Report: «При створенні», «При зміні», choices, visibility, the command «Заповнити залишками сировини замовника» (VYR-018).

Source of truth: docs/виробництво/звіт-давальцю.md (section «Поведінка полів»).
The server checks are in toller_report.py. The raw material received from the customer is the balance of the
off-balance account 022 (subconto: item, counterparty), posted by «Прийом у переробку» (ПН-6).
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_create, totals

DOCTYPE = "Toller Report"
MATERIALS = "materials_used"
OFF_BALANCE_ACCOUNT = "022"
CONTRACT_KIND = "other"
DEFAULT_BUSINESS_LINE = "Основна діяльність"
PRECISION = 2


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _set(doc, key, value):
    if isinstance(doc, dict):
        doc[key] = value
    else:
        doc.set(key, value)


def _rows(doc):
    return list(_get(doc, MATERIALS, None) or [])


def _date(doc):
    return str(_get(doc, "posting_date") or frappe.utils.today())[:10]


def _user_organization():
    """The main organization of the user, otherwise the only one."""
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    from beeone_app.company.settings import single_value

    return single_value("organization")


# ---------------------------------------------------------------- balances of the raw material (account 022)


def received_balances(doc):
    """{item: {"quantity", "amount"}} of the raw material received from the customer on the date of the document."""
    organization, counterparty = _get(doc, "organization"), _get(doc, "counterparty")
    if not organization or not counterparty:
        return {}
    from beeone_app.ledger import queries

    result = {}
    for row in queries.balance(organization, [OFF_BALANCE_ACCOUNT], _date(doc), levels=(1, 2)):
        item, owner = row["levels"]
        if owner != counterparty or (row.get("quantity") or 0) <= 0:
            continue
        result[item] = {"quantity": float(row["quantity"]), "amount": float(row.get("amount") or 0)}
    return result


def row_amount(doc, row, balances=None):
    """`amount` of a row: the book value of the receipt in proportion to the quantity."""
    balances = received_balances(doc) if balances is None else balances
    balance = balances.get(_get(row, "item"))
    if not balance or not balance["quantity"]:
        return 0.0
    return round(balance["amount"] / balance["quantity"] * float(_get(row, "quantity", 0)), PRECISION)


def recalc_amounts(doc):
    balances = received_balances(doc)
    for row in _rows(doc):
        _set(row, "amount", row_amount(doc, row, balances))


def calc_vat(doc):
    """`vat_amount` = round(processing_fee × p / 100, 2)."""
    percent = 0
    if _get(doc, "vat_rate"):
        percent = frappe.db.get_value("VAT Rate", _get(doc, "vat_rate"), "rate") or 0
    _set(doc, "vat_amount", round(float(_get(doc, "processing_fee", 0)) * float(percent) / 100, PRECISION))


# ---------------------------------------------------------------- on create


@on_create(DOCTYPE)
def on_create_toller_report(doc):
    _set(doc, "name", None)
    _set(doc, "posting_date", frappe.utils.nowdate())
    _set(doc, "posting_time", frappe.utils.nowtime())
    _set(doc, "owner", frappe.session.user)
    if not _get(doc, "organization"):
        _set(doc, "organization", _user_organization())
    if not _get(doc, "reflect_in_ledger"):
        _set(doc, "reflect_in_ledger", 1)
    if _get(doc, "processing_fee", None) is None:
        _set(doc, "processing_fee", 0)
    if not _get(doc, "business_line"):
        business_line = frappe.db.get_value(
            "Business Line", {"title": DEFAULT_BUSINESS_LINE, "deletion_mark": 0}, "name"
        )
        if business_line:
            _set(doc, "business_line", business_line)
    if not _get(doc, "service_item"):
        _set(doc, "service_item", _last_service_item(doc))
        if _get(doc, "service_item"):
            on_change_service_item(doc)
    calc_vat(doc)


def _last_service_item(doc):
    """The service of the contract, otherwise the one used last in the documents of the organization."""
    filters = {"docstatus": ["<", 2], "service_item": ["is", "set"]}
    if _get(doc, "organization"):
        filters["organization"] = _get(doc, "organization")
    last = frappe.get_all(DOCTYPE, filters=filters, pluck="service_item", order_by="creation desc", limit=1)
    return last[0] if last else None


# ---------------------------------------------------------------- on change


def _contract_belongs(doc):
    contract = _get(doc, "contract")
    if not contract:
        return True
    owner, organization = frappe.db.get_value("Counterparty Contract", contract, ["counterparty", "organization"])
    if owner != _get(doc, "counterparty"):
        return False
    return not _get(doc, "organization") or organization == _get(doc, "organization")


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """Clears the contract of another organization (a warehouse is not bound to an organization)."""
    organization = _get(doc, "organization")
    contract = _get(doc, "contract")
    if contract and frappe.db.get_value("Counterparty Contract", contract, "organization") != organization:
        _set(doc, "contract", None)
    recalc_amounts(doc)


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    """Clears the contract of another counterparty; the raw material of the former customer is not kept."""
    if not _contract_belongs(doc):
        _set(doc, "contract", None)
    recalc_amounts(doc)


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    recalc_amounts(doc)


@on_change(DOCTYPE, "service_item")
def on_change_service_item(doc, row=None):
    """The VAT rate comes from the item of the service."""
    item = _get(doc, "service_item")
    rate = frappe.db.get_value("Item", item, "vat_rate") if item else None
    if rate:
        _set(doc, "vat_rate", rate)
    calc_vat(doc)


@on_change(DOCTYPE, "processing_fee")
def on_change_processing_fee(doc, row=None):
    calc_vat(doc)


@on_change(DOCTYPE, "vat_rate")
def on_change_vat_rate(doc, row=None):
    calc_vat(doc)


@on_change(DOCTYPE, "materials_used.item")
def on_change_material_item(doc, row=None):
    if row is not None:
        _set(row, "amount", row_amount(doc, row))


@on_change(DOCTYPE, "materials_used.quantity")
def on_change_material_quantity(doc, row=None):
    if row is not None:
        _set(row, "amount", row_amount(doc, row))


# ---------------------------------------------------------------- totals


@totals(DOCTYPE)
def calc_toller_report_totals(doc):
    """VAT of the processing fee and the book value of the rows."""
    calc_vat(doc)
    recalc_amounts(doc)


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "organization")
def organization_choice(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "counterparty")
def counterparty_choice(doc, row=None):
    return {"deletion_mark": 0, "is_group": 0}


@choice(DOCTYPE, "contract", message="Договір „{значення}“ не підходить для цього документа")
def contract_choice(doc, row=None):
    return {
        "counterparty": _get(doc, "counterparty") or "",
        "organization": _get(doc, "organization") or "",
        "contract_kind": CONTRACT_KIND,
        "deletion_mark": 0,
    }


@choice(DOCTYPE, "warehouse", message="Склад „{значення}“ не підходить для цього документа")
def warehouse_choice(doc, row=None):
    return {"unit_type": "warehouse", "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "service_item", message="Номенклатура „{значення}“ не є послугою")
def service_item_choice(doc, row=None):
    return {"item_type": "service", "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "business_line")
def business_line_choice(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "products.item", message="Номенклатура „{значення}“ не є запасом")
def product_item_choice(doc, row=None):
    return {"item_type": "stock", "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "materials_used.item", message="Сировина „{значення}“ не прийнята від замовника")
def material_item_choice(doc, row=None):
    """Raw material with a positive balance of 022 for the customer."""
    return {"name": ["in", list(received_balances(doc)) or [""]]}


# ---------------------------------------------------------------- visibility


def read_only_fields(doc):
    return {"name", "amount", "vat_amount"}


def field_state(doc, field):
    """Availability of a field: {"read_only": bool, "hidden": bool}."""
    from beeone_app.company.settings import is_enabled

    hidden = False
    if field == "organization":
        hidden = not is_enabled("use_multiple_organizations")
    elif field == "vat_amount":
        policy = frappe.db.get_value(
            "Accounting Policy",
            {"organization": _get(doc, "organization"), "valid_from": ["<=", _date(doc)]},
            "vat_payer",
            order_by="valid_from desc",
        )
        hidden = not policy
    return {"read_only": field in read_only_fields(doc), "hidden": hidden}


# ---------------------------------------------------------------- command


def _document(doc):
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    if isinstance(doc, dict):
        doc = frappe.get_doc(doc)
    return doc


@frappe.whitelist()
def fill_customer_materials(doc):
    """«Заповнити залишками сировини замовника»: a row for every raw material of the customer left on 022."""
    doc = _document(doc)
    doc.set(MATERIALS, [])
    for item, balance in received_balances(doc).items():
        doc.append(
            MATERIALS,
            {
                "item": item,
                "quantity": balance["quantity"],
                "uom": frappe.db.get_value("Item", item, "stock_uom"),
                "amount": round(balance["amount"], PRECISION),
            },
        )
    return doc.as_dict()
