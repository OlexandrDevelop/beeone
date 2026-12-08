# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Customer Order: «При створенні», «При копіюванні», «При зміні» and choices of the header — number, date, operation
kind, organization, counterparty, contact person (PRD-020).

Source of truth: docs/продажі/замовлення-покупця.md (section «Поведінка полів › Шапка»).
The server checks of this part are in `customer_order_parties_checks.py`; contract chain, prices, currency, VAT and
discounts are in `customer_order_prices_form.py` (PRD-021), the service fields in `customer_order_service_form.py`.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create
from beeone_app.sales.doctype.customer_order import pricing

DOCTYPE = "Customer Order"
CONTRACT_KIND = "with_customer"
SALE = "sale"
WORK_ORDER = "work_order"
# tables that disappear when the operation kind is switched
TABLES = {SALE: ("inventory", "services", "auto_discount_detail"), WORK_ORDER: ("works", "materials", "performers")}
SWITCH_MESSAGE = "Табличні частини „Роботи“, „Матеріали“ буде очищено. Продовжити?"


def _setting(fieldname):
    """A constant of BeeOne Settings; None when the setting does not exist."""
    from beeone_app.company.settings import get_setting

    try:
        return get_setting(fieldname)
    except Exception:
        return None


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _user_organization():
    """The main organization of the user, otherwise the only one in the base; empty with several."""
    organization = _user_default("organization")
    if organization:
        return organization
    found = frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name", limit=2)
    return found[0] if len(found) == 1 else None


def _date(doc):
    return str(pricing._get(doc, "posting_date") or frappe.utils.today())[:10]


def _rows(doc, table=pricing.TABLE):
    return list(pricing._get(doc, table, []) or [])


def _read_rate(doc):
    """Rate and multiplicity on the date of the document for a currency other than the accounting one."""
    currency = pricing._get(doc, "currency")
    if not currency or currency == _setting("accounting_currency"):
        return
    rate, multiplicity = pricing._currency_rate(currency, _date(doc))
    pricing._set(doc, "exchange_rate", float(rate))
    pricing._set(doc, "exchange_multiplicity", int(multiplicity))


def _policy_taxation(doc):
    """`vat_taxation` by the accounting policy of the organization on the date of the document; None without policy."""
    organization = pricing._get(doc, "organization")
    if not organization:
        return None
    vat_payer = frappe.db.get_value(
        "Accounting Policy",
        {"organization": organization, "valid_from": ["<=", _date(doc)]},
        "vat_payer",
        order_by="valid_from desc",
    )
    if vat_payer is None:
        return None
    return "taxable" if vat_payer else "not_taxable"


def _set_taxation(doc):
    taxation = _policy_taxation(doc)
    if taxation:
        pricing._set(doc, "vat_taxation", taxation)


def _main_contract(counterparty, organization):
    """The main contract «З покупцем» of the counterparty for the organization, else the first one, else None."""
    if not counterparty:
        return None
    filters = {"counterparty": counterparty, "contract_kind": CONTRACT_KIND, "deletion_mark": 0}
    if organization:
        filters["organization"] = organization
    if frappe.get_meta("Counterparty").has_field("main_contract"):
        main = frappe.db.get_value("Counterparty", counterparty, "main_contract")
        if main and frappe.db.exists("Counterparty Contract", {**filters, "name": main}):
            return main
    found = frappe.get_all("Counterparty Contract", filters=filters, pluck="name", order_by="creation asc", limit=1)
    return found[0] if found else None


def _main_bank_account(organization):
    return frappe.db.get_value("Organization", organization, "main_bank_account") if organization else None


def _apply_contract(doc):
    """The chain of `contract` (PRD-021): currency, price type, discount type."""
    from beeone_app.sales.doctype.customer_order import customer_order_prices_form as prices

    prices.on_change_contract(doc)


# ---------------------------------------------------------------- on create / on copy / on basis


@on_create(DOCTYPE)
def on_create_parties(doc):
    now = frappe.utils.now_datetime()
    pricing._set(doc, "posting_date", now.strftime("%Y-%m-%d"))
    pricing._set(doc, "posting_time", now.strftime("%H:%M:%S"))
    if not pricing._get(doc, "operation_kind"):
        pricing._set(doc, "operation_kind", SALE)
    if not pricing._get(doc, "organization"):
        pricing._set(doc, "organization", _user_organization())
    _set_taxation(doc)


@on_copy(DOCTYPE)
def on_copy_parties(doc, source):
    """The number is new, the date and time are now, the author is the current user; the parties are the original's."""
    pricing._set(doc, "name", None)
    now = frappe.utils.now_datetime()
    pricing._set(doc, "posting_date", now.strftime("%Y-%m-%d"))
    pricing._set(doc, "posting_time", now.strftime("%H:%M:%S"))
    pricing._set(doc, "owner", frappe.session.user)
    for field in ("operation_kind", "organization", "counterparty", "contact_person"):
        pricing._set(doc, field, pricing._get(source, field))


def on_basis_parties(doc):
    """Entry on the basis of another document (PRD-034): the operation kind is «sale», the date is now."""
    pricing._set(doc, "operation_kind", SALE)
    pricing._set(doc, "posting_date", frappe.utils.nowdate())
    pricing._set(doc, "posting_time", frappe.utils.nowtime())


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    _read_rate(doc)
    _set_taxation(doc)
    if _rows(doc):
        confirm("Дата змінилася. Перезаповнити ціни на нову дату?")
        for warning in pricing.refill_prices(doc):
            frappe.msgprint(warning, indicator="orange")
    shipment = pricing._get(doc, "shipment_date")
    if shipment and str(shipment)[:10] < _date(doc):
        pricing._set(doc, "shipment_date", _date(doc))


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    """Switching sale ↔ work_order clears the tables of the vanishing kind after a confirmation."""
    kind = pricing._get(doc, "operation_kind") or SALE
    vanishing = TABLES.get(WORK_ORDER if kind == SALE else SALE, ())
    if not any(_rows(doc, table) for table in vanishing):
        return
    confirm(SWITCH_MESSAGE)
    for table in vanishing:
        if hasattr(doc, "set"):
            doc.set(table, [])
        else:
            doc[table] = []


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    organization = pricing._get(doc, "organization")
    contract = pricing._get(doc, "contract")
    if contract and frappe.db.get_value("Counterparty Contract", contract, "organization") != organization:
        new = _main_contract(pricing._get(doc, "counterparty"), organization)
        pricing._set(doc, "contract", new)
        if new:
            _apply_contract(doc)
    pricing._set(doc, "bank_account", _main_bank_account(organization))
    _set_taxation(doc)


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    counterparty = pricing._get(doc, "counterparty")
    pricing._set(doc, "contract", _main_contract(counterparty, pricing._get(doc, "organization")))
    if pricing._get(doc, "contract"):
        _apply_contract(doc)
    contact = None
    if counterparty:
        contact = frappe.db.get_value(
            "Contact Person", {"counterparty": counterparty, "is_main": 1, "deletion_mark": 0}, "name"
        )
    pricing._set(doc, "contact_person", contact)
    card = pricing._get(doc, "discount_card")
    if card:
        owner = frappe.db.get_value("Discount Card", card, "owner_counterparty")
        if owner and owner != counterparty:
            pricing._set(doc, "discount_card", None)


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "organization")
def organization_choice(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "counterparty", message="Контрагент „{значення}“ не підходить для цього документа")
def counterparty_choice(doc, row=None):
    # the filter «Покупець» is soft: a counterparty without the flag is still accepted by the save checks
    return {"deletion_mark": 0, "is_group": 0}


def preferred_counterparty_filters(doc):
    """The soft default filter of the list of counterparties (the user may drop it)."""
    return {"is_customer": 1}


@choice(DOCTYPE, "contact_person", message="Контактна особа „{значення}“ не належить контрагенту документа")
def contact_person_choice(doc, row=None):
    return {"counterparty": pricing._get(doc, "counterparty") or "", "deletion_mark": 0}


def available_operation_kinds():
    """`work_order` is available only with the option `use_work_orders`."""
    return [SALE, WORK_ORDER] if _setting("use_work_orders") else [SALE]


def field_state(doc, field):
    """Availability of a header field: {"read_only": bool, "hidden": bool}."""
    read_only = hidden = False
    if field == "operation_kind":
        hidden = not _setting("use_work_orders")
        read_only = bool(pricing._get(doc, "docstatus"))
    elif field == "name":
        read_only = "Керівник" not in frappe.get_roles()
    return {"read_only": read_only, "hidden": hidden}
