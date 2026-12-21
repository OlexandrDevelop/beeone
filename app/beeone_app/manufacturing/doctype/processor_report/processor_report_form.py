# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Processor Report: «При створенні», «При зміні», choices, visibility, the command «Заповнити залишками у переробника» (VYR-014).

Source of truth: docs/виробництво/звіт-переробника.md (section «Поведінка полів»).
The server checks are in processor_report.py. The raw material at the processor is the balance of the account 206
(subconto: item, warehouse of the processor), posted by the shipment «Передача в переробку» (ВН-6).
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_create, totals

DOCTYPE = "Processor Report"
PRODUCTS = "products"
MATERIALS = "materials_used"
PROCESSING_ACCOUNT = "206"
CONTRACT_KIND = "other"
TRANSFER_KIND = "processing_transfer"
PRECISION = 2


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _set(doc, key, value):
    if isinstance(doc, dict):
        doc[key] = value
    else:
        doc.set(key, value)


def _date(doc):
    return str(_get(doc, "posting_date") or frappe.utils.today())[:10]


def _user_organization():
    """The main organization of the user, otherwise the only one."""
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    from beeone_app.company.settings import single_value

    return single_value("organization")


def _main_warehouse():
    """The main warehouse: the one of the user, otherwise the constant of the settings."""
    warehouse = frappe.db.get_value("User Default", {"user": frappe.session.user}, "warehouse")
    if warehouse:
        return warehouse
    from beeone_app.company.settings import get_setting

    try:
        return get_setting("default_warehouse")
    except Exception:
        return None


# ---------------------------------------------------------------- balances at the processor (account 206)


def processor_balances(doc):
    """{item: quantity} of the raw material left at `processor_warehouse` on the date of the document."""
    organization, warehouse = _get(doc, "organization"), _get(doc, "processor_warehouse")
    if not organization or not warehouse:
        return {}
    from beeone_app.ledger import queries

    result = {}
    for row in queries.balance(organization, [PROCESSING_ACCOUNT], _date(doc), levels=(1, 2)):
        item, unit = row["levels"]
        if unit == warehouse and (row.get("quantity") or 0) > 0:
            result[item] = float(row["quantity"])
    return result


def transfer_of(doc):
    """The latest posted shipment «Передача в переробку» of the organization to the processor (and contract)."""
    filters = {
        "docstatus": 1,
        "operation_kind": TRANSFER_KIND,
        "organization": _get(doc, "organization"),
        "counterparty": _get(doc, "counterparty"),
    }
    if not filters["organization"] or not filters["counterparty"]:
        return None
    if _get(doc, "contract"):
        filters["contract"] = _get(doc, "contract")
    fields = ["name", "contract", "warehouse"]
    if frappe.get_meta("Sales Shipment").has_field("processor_warehouse"):
        fields.append("processor_warehouse")
    found = frappe.get_all(
        "Sales Shipment", filters=filters, fields=fields, order_by="posting_date desc, posting_time desc", limit=1
    )
    return found[0] if found else None


def calc_vat(doc):
    """`vat_amount` = round(processing_fee × p / 100, 2)."""
    percent = 0
    if _get(doc, "vat_rate"):
        percent = frappe.db.get_value("VAT Rate", _get(doc, "vat_rate"), "rate") or 0
    _set(doc, "vat_amount", round(float(_get(doc, "processing_fee", 0)) * float(percent) / 100, PRECISION))


# ---------------------------------------------------------------- on create


@on_create(DOCTYPE)
def on_create_processor_report(doc):
    _set(doc, "name", None)
    _set(doc, "posting_date", frappe.utils.nowdate())
    _set(doc, "posting_time", frappe.utils.nowtime())
    _set(doc, "owner", frappe.session.user)
    if not _get(doc, "organization"):
        _set(doc, "organization", _user_organization())
    if not _get(doc, "reflect_in_ledger"):
        _set(doc, "reflect_in_ledger", 1)
    if not _get(doc, "warehouse"):
        _set(doc, "warehouse", _main_warehouse())
    if _get(doc, "processing_fee", None) is None:
        _set(doc, "processing_fee", 0)
    if _get(doc, "counterparty"):
        on_change_counterparty(doc)
    if not _get(doc, "vat_rate"):
        rate = _default_vat_rate(doc)
        if rate:
            _set(doc, "vat_rate", rate)
    calc_vat(doc)


def _default_vat_rate(doc):
    """The VAT rate of the contract, otherwise the one of the organization."""
    contract = _get(doc, "contract")
    rate = frappe.db.get_value("Counterparty Contract", contract, "vat_rate") if contract else None
    if rate:
        return rate
    # «організації»: the organization has no own rate field — the default VAT rate of the accounting settings
    if frappe.get_meta("Organization").has_field("vat_rate"):
        rate = frappe.db.get_value("Organization", _get(doc, "organization"), "vat_rate")
    if not rate:
        from beeone_app.company.settings import get_setting

        rate = get_setting("default_vat_rate")
    return rate


# ---------------------------------------------------------------- on change


def _contract_belongs(doc):
    contract = _get(doc, "contract")
    if not contract:
        return True
    owner, organization = frappe.db.get_value("Counterparty Contract", contract, ["counterparty", "organization"])
    if owner != _get(doc, "counterparty"):
        return False
    return not _get(doc, "organization") or organization == _get(doc, "organization")


def unit_organization(unit):
    """Organization of a warehouse; None while the Business Unit has no such field (a warehouse is common to all)."""
    if not unit or not frappe.get_meta("Business Unit").has_field("organization"):
        return None
    return frappe.db.get_value("Business Unit", unit, "organization")


def _warehouse_foreign(doc, field):
    unit = _get(doc, field)
    organization = _get(doc, "organization")
    if not unit or not organization:
        return False
    owner = unit_organization(unit)
    return bool(owner) and owner != organization


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """Clears the warehouses and the contract of another organization."""
    for field in ("warehouse", "processor_warehouse"):
        if _warehouse_foreign(doc, field):
            _set(doc, field, None)
    contract = _get(doc, "contract")
    if contract and frappe.db.get_value("Counterparty Contract", contract, "organization") != _get(doc, "organization"):
        _set(doc, "contract", None)


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    """Clears the contract of another counterparty; `processor_warehouse` is the one of the transfer."""
    if not _contract_belongs(doc):
        _set(doc, "contract", None)
    transfer = transfer_of(doc)
    if not transfer:
        return
    if not _get(doc, "contract") and transfer.get("contract"):
        _set(doc, "contract", transfer["contract"])
    warehouse = transfer.get("processor_warehouse") or transfer.get("warehouse")
    if warehouse:
        _set(doc, "processor_warehouse", warehouse)


@on_change(DOCTYPE, "processing_fee")
def on_change_processing_fee(doc, row=None):
    calc_vat(doc)


@on_change(DOCTYPE, "vat_rate")
def on_change_vat_rate(doc, row=None):
    calc_vat(doc)


def _previous_quantity(row):
    """The quantity before the change: the hint of the caller, otherwise the saved one."""
    hint = _get(row, "_previous_quantity", None)
    if hint is not None:
        return float(hint)
    name = _get(row, "name")
    if name and not str(name).startswith("new-"):
        saved = frappe.db.get_value("Processor Report Product", name, "quantity")
        if saved is not None:
            return float(saved)
    return None


@on_change(DOCTYPE, "products.item")
def on_change_product_item(doc, row=None):
    """The unit is the document one, the quantity is 1."""
    if row is None:
        return
    item = _get(row, "item")
    if item:
        from beeone_app.products.platform import get_document_uom
        doc_uom = get_document_uom(item)
        _set(row, "uom", doc_uom["uom"])
    if not _get(row, "quantity"):
        _set(row, "quantity", 1)
    if not _get(row, "distribution_base"):
        _set(row, "distribution_base", _get(row, "quantity"))
    _set(row, "_previous_quantity", _get(row, "quantity"))


@on_change(DOCTYPE, "products.quantity")
def on_change_product_quantity(doc, row=None):
    """`distribution_base` follows the quantity unless it was changed by hand."""
    if row is None:
        return
    base, previous = _get(row, "distribution_base", 0), _previous_quantity(row)
    if not base or previous is None or float(base) == previous:
        _set(row, "distribution_base", _get(row, "quantity"))
    _set(row, "_previous_quantity", _get(row, "quantity"))


@on_change(DOCTYPE, "materials_used.item")
def on_change_material_item(doc, row=None):
    if row is not None and _get(row, "item"):
        from beeone_app.products.platform import get_document_uom
        doc_uom = get_document_uom(_get(row, "item"))
        _set(row, "uom", doc_uom["uom"])


# ---------------------------------------------------------------- totals


@totals(DOCTYPE)
def calc_processor_report_totals(doc):
    """VAT of the processing fee; a manual VAT is kept by the user until the fee or the rate changes."""
    if _get(doc, "vat_amount", None) is None:
        calc_vat(doc)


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


@choice(DOCTYPE, "processor_warehouse", message="Склад „{значення}“ не підходить для цього документа")
def processor_warehouse_choice(doc, row=None):
    """Warehouses of the organization with raw material of the processor left on 206."""
    organization = _get(doc, "organization")
    filters = {"unit_type": ["in", ["warehouse", "retail_store"]], "is_group": 0, "deletion_mark": 0}
    if organization and frappe.get_meta("Business Unit").has_field("organization"):
        filters["organization"] = organization
    return filters


@choice(DOCTYPE, "warehouse", message="Склад „{значення}“ не підходить для цього документа")
def warehouse_choice(doc, row=None):
    filters = {"unit_type": ["in", ["warehouse", "retail_store"]], "is_group": 0, "deletion_mark": 0}
    if _get(doc, "organization") and frappe.get_meta("Business Unit").has_field("organization"):
        filters["organization"] = _get(doc, "organization")
    return filters


@choice(DOCTYPE, "vat_rate")
def vat_rate_choice(doc, row=None):
    return {}


@choice(DOCTYPE, "products.item", message="Номенклатура „{значення}“ не є запасом")
def product_item_choice(doc, row=None):
    return {"item_type": "stock", "is_group": 0}


@choice(DOCTYPE, "materials_used.item", message="Номенклатура „{значення}“ немає на складі переробника")
def material_item_choice(doc, row=None):
    """Raw material with a positive balance of 206 on `processor_warehouse`."""
    return {"name": ["in", list(processor_balances(doc)) or [""]]}


# ---------------------------------------------------------------- visibility


def read_only_fields(doc):
    return {"name", "products.cost", "materials_used.cost"}


def field_state(doc, field):
    """Availability of a field: {"read_only": bool, "hidden": bool}. `vat_amount` stays editable (VAT of the invoice)."""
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
def fill_processor_materials(doc):
    """«Заповнити залишками у переробника»: a row for every raw material left on 206 at `processor_warehouse`."""
    doc = _document(doc)
    doc.set(MATERIALS, [])
    for item, quantity in processor_balances(doc).items():
        doc.append(
            MATERIALS,
            {"item": item, "quantity": quantity, "uom": frappe.db.get_value("Item", item, "stock_uom")},
        )
    return doc.as_dict()
