# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Return: header behaviour — number, date, operation kind, organization, counterparty, contract, base shipment (PRD-110).

Source of truth: docs/продажі/повернення-від-покупця.md (section «Поведінка полів › Шапка»).
The server checks of the header are registered here too (the task write set is this file only).
Warehouse, currency, VAT and service fields are in PRD-111, rows in PRD-112, 113, the rest of the checks in PRD-114.
"""

import frappe
from frappe import _

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_return.customer_return_registry import post_check, save_check

DOCTYPE = "Customer Return"
TABLE = "inventory"
COMMISSION = "from_commission_agent"
SHIPMENT_KIND = {"from_customer": "sale", COMMISSION: "commission_transfer"}
CONTRACT_KIND = {"from_customer": "with_customer", COMMISSION: "with_commission_agent"}
SHIPMENT_PULLED = (
    "organization",
    "counterparty",
    "contract",
    "warehouse",
    "currency",
    "exchange_rate",
    "exchange_multiplicity",
    "vat_taxation",
    "amount_includes_vat",
    "business_line",
)


def _setting(fieldname):
    """A constant of BeeOne Settings; None when the setting does not exist."""
    from beeone_app.company.settings import get_setting

    try:
        return get_setting(fieldname)
    except Exception:
        return None


def _rows(doc):
    return list(pricing._get(doc, TABLE, []))


def _date(doc):
    return str(pricing._get(doc, "posting_date") or frappe.utils.today())[:10]


def _kind(doc):
    return pricing._get(doc, "operation_kind") or "from_customer"


def _user_organization():
    """The main organization of the user, otherwise the only one."""
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    from beeone_app.company.settings import single_value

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


def _main_contract(doc):
    """The main contract of the counterparty for the organization (kind by the operation kind); None when there is no single one."""
    counterparty = pricing._get(doc, "counterparty")
    if not counterparty:
        return None
    organization = pricing._get(doc, "organization")
    filters = {"counterparty": counterparty, "contract_kind": CONTRACT_KIND[_kind(doc)], "deletion_mark": 0}
    if organization:
        filters["organization"] = organization
    if frappe.get_meta("Counterparty").has_field("main_contract"):
        main = frappe.db.get_value("Counterparty", counterparty, "main_contract")
        if main and frappe.db.exists("Counterparty Contract", {**filters, "name": main}):
            return main
        return None
    found = frappe.get_all("Counterparty Contract", filters=filters, pluck="name", limit=2)
    return found[0] if len(found) == 1 else None


def _shipment(doc):
    name = pricing._get(doc, "base_shipment")
    if not name:
        return None
    return frappe.db.get_value(
        "Sales Shipment", name, ["organization", "counterparty", "posting_date", "posting_time"], as_dict=True
    )


def _clear_foreign_base(doc, *fields):
    """Clear `base_shipment` when the shipment differs from the document by one of `fields`."""
    shipment = _shipment(doc)
    if shipment and any(shipment.get(f) != pricing._get(doc, f) for f in fields):
        pricing._set(doc, "base_shipment", None)


# ---------------------------------------------------------------- on create / on copy


@on_create(DOCTYPE)
def on_create_header(doc):
    pricing._set(doc, "name", None)
    pricing._set(doc, "posting_date", frappe.utils.nowdate())
    pricing._set(doc, "posting_time", frappe.utils.nowtime())
    pricing._set(doc, "operation_kind", "from_customer")
    if not pricing._get(doc, "organization"):
        pricing._set(doc, "organization", _user_organization())
    pricing._set(doc, "owner", frappe.session.user)


@on_copy(DOCTYPE)
def on_copy_header(doc, source):
    pricing._set(doc, "name", None)
    pricing._set(doc, "posting_date", frappe.utils.nowdate())
    pricing._set(doc, "posting_time", frappe.utils.nowtime())


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    _read_rate(doc)
    taxation = _policy_taxation(doc)
    if taxation:
        pricing._set(doc, "vat_taxation", taxation)


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    # the contract and the shipment of the other kind do not fit; the form hides columns and price/VAT
    # fields for from_commission_agent through field_state
    pricing._set(doc, "contract", None)
    pricing._set(doc, "base_shipment", None)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    pricing._set(doc, "contract", _main_contract(doc))
    taxation = _policy_taxation(doc)
    if taxation:
        pricing._set(doc, "vat_taxation", taxation)
    _clear_foreign_base(doc, "organization")


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    pricing._set(doc, "contract", _main_contract(doc))
    _clear_foreign_base(doc, "counterparty")  # the rows stay


@on_change(DOCTYPE, "contract")
def on_change_contract(doc, row=None):
    contract = pricing._get(doc, "contract")
    if not contract:
        return
    currency = frappe.db.get_value("Counterparty Contract", contract, "settlement_currency")
    if currency:
        pricing._set(doc, "currency", currency)
        _read_rate(doc)


def _fill_rows(doc):
    """A9 `fill_from_shipment` (PRD-112); skipped while that module is not delivered."""
    try:
        from beeone_app.sales.doctype.customer_return.customer_return_inventory_form import fill_from_shipment
    except ImportError:
        return
    fill_from_shipment(doc)


@on_change(DOCTYPE, "base_shipment")
def on_change_base_shipment(doc, row=None):
    name = pricing._get(doc, "base_shipment")
    if not name:
        return
    shipment = frappe.db.get_value("Sales Shipment", name, list(SHIPMENT_PULLED) + ["customer_order"], as_dict=True)
    if not shipment:
        return
    for fieldname in SHIPMENT_PULLED:
        pricing._set(doc, fieldname, shipment.get(fieldname))
    pricing._set(doc, "restore_order_balance", 1 if shipment.get("customer_order") else 0)
    if not _rows(doc):
        confirm("Заповнити рядки за накладною?")
        _fill_rows(doc)


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "counterparty", message="Контрагент „{значення}“ не підходить для повернення")
def counterparty_choice(doc, row=None):
    return {"deletion_mark": 0, "is_group": 0}


@choice(DOCTYPE, "contract", message="Договір „{значення}“ не підходить для цього документа")
def contract_choice(doc, row=None):
    return {
        "counterparty": pricing._get(doc, "counterparty") or "",
        "organization": pricing._get(doc, "organization") or "",
        "contract_kind": CONTRACT_KIND[_kind(doc)],
        "deletion_mark": 0,
    }


@choice(DOCTYPE, "base_shipment", message="Накладна „{значення}“ не підходить для повернення")
def base_shipment_choice(doc, row=None):
    return {
        "counterparty": pricing._get(doc, "counterparty") or "",
        "organization": pricing._get(doc, "organization") or "",
        "operation_kind": SHIPMENT_KIND[_kind(doc)],
        "docstatus": 1,
        "deletion_mark": 0,
    }


# ---------------------------------------------------------------- visibility


def field_state(doc, field):
    """Availability of a header field: {"read_only": bool, "hidden": bool}."""
    from beeone_app.company.settings import is_enabled

    read_only = hidden = False
    if field == "organization":
        hidden = not is_enabled("use_multiple_organizations")
    elif field == "contract":
        hidden = not is_enabled("use_contracts")
    elif field == "operation_kind":
        hidden = not is_enabled("use_commission_out")
    elif field in ("vat_taxation", "amount_includes_vat"):
        read_only = bool(pricing._get(doc, "base_shipment"))
        hidden = _kind(doc) == COMMISSION
    elif field in ("currency", "exchange_rate", "exchange_multiplicity"):
        hidden = _kind(doc) == COMMISSION
    elif field in ("name", "owner"):
        read_only = True
    return {"read_only": read_only, "hidden": hidden}


# ---------------------------------------------------------------- server checks


@save_check
def check_header(doc):
    for fieldname, label in (("organization", "Організація"), ("counterparty", "Контрагент")):
        if not doc.get(fieldname):
            frappe.throw(_("Не заповнено поле „{0}“").format(_(label)), frappe.MandatoryError)
    if doc.get("operation_kind") == COMMISSION and not _setting("use_commission_out"):
        frappe.throw(_("Вид операції „{0}“ недоступний").format(doc.operation_kind), frappe.ValidationError)
    _check_number(doc)
    if frappe.db.get_value("Counterparty", doc.counterparty, "is_group"):
        frappe.throw(
            _("„{0}“ — група контрагентів, вибрати можна лише елемент").format(doc.counterparty),
            frappe.ValidationError,
        )
    _check_contract(doc)
    _check_base_shipment(doc)


def _check_number(doc):
    """The number is unique within the organization and the year."""
    if not doc.get("name") or not doc.is_new():
        return
    year = str(doc.get("posting_date") or "")[:4]
    rows = frappe.get_all(
        DOCTYPE,
        filters={"name": doc.name, "organization": doc.organization, "docstatus": ["<", 2]},
        fields=["posting_date"],
    )
    if any(str(row.posting_date or "")[:4] == year for row in rows):
        frappe.throw(_("Номер „{0}“ уже використовується").format(doc.name), frappe.DuplicateEntryError)


def _check_contract(doc):
    if not doc.get("contract"):
        return
    contract = frappe.db.get_value(
        "Counterparty Contract", doc.contract, ["counterparty", "organization", "contract_kind"], as_dict=True
    )
    if not contract or (contract.counterparty, contract.organization, contract.contract_kind) != (
        doc.counterparty,
        doc.organization,
        CONTRACT_KIND[_kind(doc)],
    ):
        frappe.throw(
            _("Договір „{0}“ не належить контрагенту „{1}“ або має інший вид").format(doc.contract, doc.counterparty),
            frappe.ValidationError,
        )


def _check_base_shipment(doc):
    shipment = _shipment(doc)
    if shipment and shipment.counterparty != doc.counterparty:
        frappe.throw(
            _("Накладна „{0}“ належить іншому контрагенту").format(doc.base_shipment), frappe.ValidationError
        )


@post_check
def check_posting(doc):
    if not doc.get("operation_kind"):
        frappe.throw(_("Не заповнено поле „Вид операції“"), frappe.MandatoryError)
    if doc.operation_kind == COMMISSION and not _setting("use_commission_out"):
        frappe.throw(_("Повернення від комісіонера не проводиться: вимкнено використання комісії"), frappe.ValidationError)
    shipment = _shipment(doc)
    if shipment:
        shipped = (str(shipment.posting_date), str(shipment.posting_time or "00:00:00"))
        returned = (str(doc.posting_date), str(doc.posting_time or "00:00:00"))
        if frappe.utils.get_datetime(" ".join(returned)) < frappe.utils.get_datetime(" ".join(shipped)):
            frappe.throw(_("Повернення раніше за відвантаження"), frappe.ValidationError)
