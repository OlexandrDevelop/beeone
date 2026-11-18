# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Service Act: «При створенні», «При копіюванні», «При зміні», choices and visibility of the header (PRD-090).

Source of truth: docs/продажі/акт-виконаних-робіт.md (section «Поведінка полів › Шапка»).
The server checks are in service_act_parties_checks.py, the handler of `customer_order` is in PRD-097,
price, currency, VAT and business line are in PRD-091.
"""

import frappe

from hivefirm.core.choice import choice
from hivefirm.core.forms import confirm, on_change, on_copy, on_create
from hivefirm.sales.doctype.customer_order import pricing

DOCTYPE = "Service Act"
TABLE = "services"
CONTRACT_KIND = "with_customer"
SERVICE_TYPES = ("service", "work")


def _setting(fieldname):
    """A constant of HiveFirm Settings; None when the setting does not exist."""
    from hivefirm.company.settings import get_setting

    try:
        return get_setting(fieldname)
    except Exception:
        return None


def _rows(doc):
    return list(pricing._get(doc, TABLE, []))


def _date(doc):
    return str(pricing._get(doc, "posting_date") or frappe.utils.today())[:10]


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _user_organization():
    """The main organization of the user, otherwise the only one (default_organization)."""
    organization = _user_default("organization")
    if organization:
        return organization
    from hivefirm.company.settings import single_value

    return single_value("organization")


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


def _main_contract(counterparty, organization):
    """The main contract «З покупцем» of the counterparty for the organization; None when there is no single one."""
    if not counterparty:
        return None
    filters = {"counterparty": counterparty, "contract_kind": CONTRACT_KIND, "deletion_mark": 0}
    if organization:
        filters["organization"] = organization
    if frappe.get_meta("Counterparty").has_field("main_contract"):
        main = frappe.db.get_value("Counterparty", counterparty, "main_contract")
        if main and frappe.db.exists("Counterparty Contract", {**filters, "name": main}):
            return main
        return None
    found = frappe.get_all("Counterparty Contract", filters=filters, pluck="name", limit=2)
    return found[0] if len(found) == 1 else None


def _refill_prices(doc):
    """A3 for the rows of «Послуги»: prices again, then the totals."""
    for row in _rows(doc):
        price, warning = pricing.price_for_row(doc, row)
        pricing._set(row, "price", price)
        pricing.recalc_row(doc, row)
        if warning:
            frappe.msgprint(warning, indicator="orange")
    pricing.recalc_totals(doc, (TABLE,))


# ---------------------------------------------------------------- on create / on copy


@on_create(DOCTYPE)
def on_create_parties(doc):
    pricing._set(doc, "name", None)
    pricing._set(doc, "posting_date", frappe.utils.nowdate())
    pricing._set(doc, "posting_time", frappe.utils.nowtime())
    if not pricing._get(doc, "organization"):
        pricing._set(doc, "organization", _user_organization())
    if not pricing._get(doc, "department"):
        pricing._set(doc, "department", _user_default("department") or _setting("default_department"))
    pricing._set(doc, "owner", frappe.session.user)


@on_copy(DOCTYPE)
def on_copy_parties(doc, source):
    pricing._set(doc, "name", None)
    pricing._set(doc, "posting_date", frappe.utils.nowdate())
    pricing._set(doc, "posting_time", frappe.utils.nowtime())
    _read_rate(doc)


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    _read_rate(doc)
    taxation = _policy_taxation(doc)
    if taxation:
        pricing._set(doc, "vat_taxation", taxation)
    if _rows(doc):
        confirm("Дата змінилася. Перезаповнити ціни на нову дату?")
        _refill_prices(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    pricing._set(
        doc,
        "contract",
        _main_contract(pricing._get(doc, "counterparty"), pricing._get(doc, "organization")),
    )
    taxation = _policy_taxation(doc)
    if taxation:
        pricing._set(doc, "vat_taxation", taxation)


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    counterparty = pricing._get(doc, "counterparty")
    pricing._set(doc, "contract", _main_contract(counterparty, pricing._get(doc, "organization")))
    order = pricing._get(doc, "customer_order")
    if order and frappe.db.get_value("Customer Order", order, "counterparty") != counterparty:
        pricing._set(doc, "customer_order", None)
    for line in _rows(doc):
        row_order = pricing._get(line, "row_order")
        if row_order and frappe.db.get_value("Customer Order", row_order, "counterparty") != counterparty:
            pricing._set(line, "row_order", None)


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "organization")
def organization_choice(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "counterparty", message="Контрагент „{значення}“ не підходить для акта")
def counterparty_choice(doc, row=None):
    return {"deletion_mark": 0, "is_group": 0, "is_customer": 1}


@choice(DOCTYPE, "contract", message="Договір „{значення}“ не підходить для цього документа")
def contract_choice(doc, row=None):
    return {
        "counterparty": pricing._get(doc, "counterparty") or "",
        "organization": pricing._get(doc, "organization") or "",
        "contract_kind": CONTRACT_KIND,
        "deletion_mark": 0,
    }


def _orders_with_service_balance():
    """Orders whose balance in the register «Замовлення покупців» is positive for rows of services and works."""
    rows = frappe.db.sql(
        """
        select r.customer_order
        from `tabCustomer Orders Register` r
        join `tabItem` i on i.name = r.item
        where i.item_type in %(types)s
        group by r.customer_order
        having sum(case when r.direction = 'receipt' then r.qty else -r.qty end) > 0
        """,
        {"types": SERVICE_TYPES},
    )
    return [row[0] for row in rows]


@choice(DOCTYPE, "customer_order", message="Замовлення „{значення}“ не підходить для цього документа")
def customer_order_choice(doc, row=None):
    canceled = frappe.get_all("Customer Order State", filters={"state_group": "canceled"}, pluck="name")
    filters = {
        "counterparty": pricing._get(doc, "counterparty") or "",
        "organization": pricing._get(doc, "organization") or "",
        "deletion_mark": 0,
        "name": ["in", _orders_with_service_balance() or [""]],
    }
    if canceled:
        filters["order_state"] = ["not in", canceled]
    return filters


@choice(DOCTYPE, "department", message="Структурна одиниця „{значення}“ не є підрозділом")
def department_choice(doc, row=None):
    return {"unit_type": "department", "is_group": 0, "deletion_mark": 0}


# ---------------------------------------------------------------- visibility


def field_state(doc, field):
    """Availability of a header field: {"read_only": bool, "hidden": bool}."""
    from hivefirm.company.settings import is_enabled

    read_only = hidden = False
    if field == "organization":
        hidden = not is_enabled("use_multiple_organizations")
    elif field == "contract":
        hidden = not is_enabled("use_contracts")
    elif field == "department":
        hidden = (
            frappe.db.count("Business Unit", {"unit_type": "department", "is_group": 0, "deletion_mark": 0}) <= 1
        )
    elif field in ("name", "owner"):
        read_only = True
    return {"read_only": read_only, "hidden": hidden}
