# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header field behaviour of the POS Register form (ROZ-040, FND-004).

Source of truth: docs/роздріб/каси-рро.md, "Поведінка полів › Шапка".
Choice restrictions are ROZ-041, checks on save are ROZ-042, the cashiers table is ROZ-043.
"""

import frappe

from hivefirm.company.doctype.cash_box.cash_box_form import default_organization
from hivefirm.company.settings import get_setting
from hivefirm.company.utils import next_code
from hivefirm.core.forms import on_change, on_copy, on_create

DOCTYPE = "POS Register"
CODE_DIGITS = 9
TITLE_PREFIX = "Каса "
MAIN_CASH_BOX = "Основна каса"
ORGANIZATION_DEPENDENTS = ("store", "warehouse", "fiscal_device", "cash_box", "acquiring_contract", "retail_contract")


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _only(doctype, filters):
    """The single matching record, else None."""
    found = frappe.get_all(doctype, filters=filters, pluck="name", limit=2, ignore_permissions=True)
    return found[0] if len(found) == 1 else None


def _fill_fiscal_device(doc):
    if not doc.organization or doc.fiscal_device:
        return
    busy = frappe.get_all(
        "POS Register",
        filters={"name": ["!=", doc.name or ""], "fiscal_device": ["is", "set"]},
        pluck="fiscal_device",
        ignore_permissions=True,
    )
    filters = {"organization": doc.organization, "deletion_mark": 0}
    if busy:
        filters["name"] = ["not in", busy]
    doc.fiscal_device = _only("Fiscal Device Setting", filters)


def _fill_cash_box(doc):
    if not doc.organization or doc.cash_box:
        return
    filters = {"organization": doc.organization, "deletion_mark": 0}
    if doc.currency:
        filters["currency"] = doc.currency
    doc.cash_box = _only("Cash Box", filters) or _only("Cash Box", {**filters, "title": MAIN_CASH_BOX})


def _fill_acquiring(doc):
    if not doc.organization or doc.acquiring_contract:
        return
    doc.acquiring_contract = _only(
        "Acquiring Terminal", {"organization": doc.organization, "deletion_mark": 0, "is_inactive": 0}
    )


def _main_contract(counterparty, organization):
    """The main customer contract of the counterparty in the organization (`main_contract` when the structure has it)."""
    if not counterparty or not organization:
        return None
    filters = {
        "counterparty": counterparty,
        "organization": organization,
        "contract_kind": "with_customer",
        "deletion_mark": 0,
    }
    if frappe.get_meta("Counterparty").has_field("main_contract"):
        main = frappe.db.get_value("Counterparty", counterparty, "main_contract")
        if main and frappe.db.exists("Counterparty Contract", {**filters, "name": main}):
            return main
        return None
    found = frappe.get_all(
        "Counterparty Contract", filters=filters, pluck="name", order_by="creation asc, name asc", limit=1
    )
    return found[0] if found else None


def _fill_retail_contract(doc):
    if doc.retail_customer and not doc.retail_contract:
        doc.retail_contract = _main_contract(doc.retail_customer, doc.organization)


def _fill_dependents(doc):
    """Item 1 for the fields that depend on the organization and the currency."""
    _fill_fiscal_device(doc)
    _fill_cash_box(doc)
    _fill_acquiring(doc)
    _fill_retail_contract(doc)


@on_create(DOCTYPE)
def on_create_pos_register(doc):
    doc.code = doc.code or next_code(DOCTYPE, CODE_DIGITS)
    doc.organization = default_organization()
    doc.currency = get_setting("accounting_currency") or None
    doc.allow_negative_stock = 0
    doc.print_receipt = 1
    doc.deletion_mark = 0
    doc.retail_customer = frappe.db.get_value("Counterparty", {"predefined_id": "retail_customer"}, "name")
    doc.business_line = get_setting("default_business_line") or None
    _fill_dependents(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    for field in ORGANIZATION_DEPENDENTS:
        doc.set(field, None)
    _fill_dependents(doc)


def _autofilled_title(title):
    """The title is empty or was composed as «Каса {store title}»."""
    if not title:
        return True
    if not title.startswith(TITLE_PREFIX):
        return False
    return bool(frappe.db.exists("Business Unit", {"title": title[len(TITLE_PREFIX):]}))


@on_change(DOCTYPE, "store")
def on_change_store(doc, row=None):
    if not doc.store:
        return
    title, price_type = frappe.db.get_value("Business Unit", doc.store, ["title", "retail_price_type"]) or (None, None)
    if _autofilled_title(doc.title):
        doc.title = TITLE_PREFIX + (title or doc.store)
    doc.warehouse = doc.store
    doc.price_type = price_type


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    doc.cash_box = None
    _fill_cash_box(doc)


@on_change(DOCTYPE, "retail_customer")
def on_change_retail_customer(doc, row=None):
    doc.retail_contract = None
    _fill_retail_contract(doc)


@on_copy(DOCTYPE)
def on_copy_pos_register(doc, source):
    doc.code = next_code(DOCTYPE, CODE_DIGITS)
    doc.title = (_get(source, "title") or "") + " (копія)"
    doc.fiscal_device = None  # one register - one device
    doc.deletion_mark = 0
    doc.disabled = 0
