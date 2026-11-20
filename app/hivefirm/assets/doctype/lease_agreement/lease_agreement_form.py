# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Lease Agreement: «При створенні», «При копіюванні», «При зміні», choices of the header (MAI-015).

Source of truth: docs/майно/договори-оренди.md (section «Поведінка полів › Шапка»).
Server checks (posted documents, uniqueness, dates) come in MAI-017; the schedule calculation in MAI-016.
"""

import frappe

from hivefirm.assets import enums
from hivefirm.core.choice import choice
from hivefirm.core.forms import confirm, on_change, on_copy, on_create

DOCTYPE = "Lease Agreement"
OTHER_KIND = "other"
OPERATING_FIELDS = ("off_balance_value", "monthly_rent", "income_expense_item")
FINANCE_FIELDS = ("asset", "fair_value", "discount_rate", "present_value", "recognised_value", "effective_rate")
SCHEDULE = "schedule"
NUMERIC = ("off_balance_value", "monthly_rent", "fair_value", "discount_rate")


def _get(doc, field, default=None):
    value = doc.get(field, default) if hasattr(doc, "get") else getattr(doc, field, default)
    return default if value is None else value


def _set(doc, field, value):
    if isinstance(doc, dict):
        doc[field] = value
    else:
        doc.set(field, value)


def _exempt_vat_rate():
    """The predefined rate «Без ПДВ» (created when the database has none yet)."""
    name = frappe.db.get_value("VAT Rate", {"vat_kind": "exempt"}, "name")
    if name:
        return name
    rate = frappe.get_doc({"doctype": "VAT Rate", "vat_name": "Без ПДВ", "vat_kind": "exempt", "rate": 0})
    rate.insert(ignore_permissions=True)
    return rate.name


def _default_vat_rate():
    from hivefirm.company.settings import get_setting

    try:
        return get_setting("default_vat_rate")
    except Exception:
        return None


def _is_vat_exempt_lessor(counterparty):
    """The lessor is not a VAT payer: the counterparty is an own organization whose accounting policy says so.

    The catalog Counterparty stores no VAT-payer flag, the policy of the organization is the only source.
    """
    if not counterparty:
        return False
    organization = frappe.db.get_value("Organization", {"own_counterparty": counterparty}, "name")
    if not organization:
        return False
    vat_payer = frappe.db.get_value(
        "Accounting Policy",
        {"organization": organization, "valid_from": ["<=", frappe.utils.today()]},
        "vat_payer",
        order_by="valid_from desc",
    )
    return vat_payer is not None and not vat_payer


def fill_vat_rate(doc):
    if _is_vat_exempt_lessor(_get(doc, "counterparty")):
        _set(doc, "vat_rate", _exempt_vat_rate())
    else:
        _set(doc, "vat_rate", _default_vat_rate())


def _rent_item():
    """The predefined item «Оренда», if the database has it."""
    if not frappe.db.table_exists("Income Expense Item"):
        return None
    return frappe.db.get_value("Income Expense Item", {"predefined_id": "rent"}, "name")


@on_create(DOCTYPE)
def on_create_lease(doc):
    _set(doc, "lease_kind", enums.default("lease_kind"))
    _set(doc, "counterparty", None)
    _set(doc, "contract", None)
    _set(doc, "organization", None)
    _set(doc, "start_date", None)
    _set(doc, "end_date", None)
    _set(doc, "off_balance_value", 0)
    _set(doc, "monthly_rent", 0)
    _set(doc, "income_expense_item", _rent_item())
    _set(doc, "fair_value", 0)
    _set(doc, "discount_rate", 0)
    fill_vat_rate(doc)


@on_copy(DOCTYPE)
def on_copy_lease(doc, source):
    _set(doc, "code", None)
    _set(doc, "title", None)


def _clear(doc, fields, with_schedule):
    for field in fields:
        _set(doc, field, 0 if field in NUMERIC else None)
    if with_schedule:
        _set(doc, SCHEDULE, [])


def _filled(doc, fields, with_schedule):
    for field in fields:
        if _get(doc, field):
            return True
    return bool(with_schedule and _get(doc, SCHEDULE))


@on_change(DOCTYPE, "lease_kind")
def on_change_lease_kind(doc, row=None):
    """Switches the visible fields (depends_on) and clears the fields of the previous kind after confirmation."""
    kind = _get(doc, "lease_kind")
    if kind not in enums.ids("lease_kind"):
        return
    previous = OPERATING_FIELDS if kind == "finance" else FINANCE_FIELDS
    with_schedule = kind == "operating"
    previous_kind = "operating" if kind == "finance" else "finance"
    if not _filled(doc, previous, with_schedule):
        return
    confirm(
        f"Поля виду „{enums.label('lease_kind', previous_kind)}“ буде очищено. Продовжити?",
        key="lease_kind_clear",
    )
    _clear(doc, previous, with_schedule)


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    """A contract of another lessor is cleared; the only contract of kind «Інше» of the lessor is substituted."""
    counterparty = _get(doc, "counterparty")
    contract = _get(doc, "contract")
    if contract and frappe.db.get_value("Counterparty Contract", contract, "counterparty") != counterparty:
        _set(doc, "contract", None)
        _set(doc, "organization", None)
        contract = None
    if counterparty and not contract:
        found = frappe.get_all(
            "Counterparty Contract",
            filters={"counterparty": counterparty, "contract_kind": OTHER_KIND},
            pluck="name",
            limit=2,
            ignore_permissions=True,
        )
        if len(found) == 1:
            _set(doc, "contract", found[0])
            on_change_contract(doc)
    if not _get(doc, "vat_rate") or _is_vat_exempt_lessor(counterparty):
        fill_vat_rate(doc)


@on_change(DOCTYPE, "contract")
def on_change_contract(doc, row=None):
    """The contract fills the organization and the start of the lease (the date of the contract)."""
    contract = _get(doc, "contract")
    if not contract:
        return
    values = frappe.db.get_value("Counterparty Contract", contract, ["organization", "contract_date"], as_dict=True)
    if not values:
        return
    _set(doc, "organization", values.organization)
    if values.contract_date:
        _set(doc, "start_date", values.contract_date)


@on_change(DOCTYPE, "asset")
def on_change_asset(doc, row=None):
    """The chosen asset fills the description of the object when it is empty."""
    asset = _get(doc, "asset")
    if asset and not str(_get(doc, "object_name") or "").strip():
        _set(doc, "object_name", frappe.db.get_value("Fixed Asset", asset, "title"))


@choice(DOCTYPE, "contract", message="Договір «{значення}» не належить орендодавцю")
def choose_contract(doc, row=None):
    return {"counterparty": _get(doc, "counterparty") or "", "contract_kind": OTHER_KIND}


@choice(DOCTYPE, "counterparty", message="„{значення}“ — група контрагентів, вибрати можна лише елемент")
def choose_counterparty(doc, row=None):
    return {"is_group": 0}


@choice(DOCTYPE, "asset", message="Майно «{значення}» уже прийнято до обліку")
def choose_asset(doc, row=None):
    return {"asset_state": "not_accepted", "is_group": 0}


@choice(DOCTYPE, "income_expense_item", message="Стаття «{значення}» не є статтею витрат")
def choose_income_expense_item(doc, row=None):
    return {"item_kind": "expense"}


@frappe.whitelist()
def create_asset(doc):
    """Command «Створити»: a new Fixed Asset named by `object_name`, returned to be put into `asset`."""
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    title = str(_get(doc, "object_name") or "").strip()
    if not title:
        frappe.throw(frappe._("Не вказано орендований об'єкт"))
    asset = frappe.get_doc({"doctype": "Fixed Asset", "title": title[:100], "full_name": title[:250]})
    asset.insert()
    _set(doc, "asset", asset.name)
    return asset.name
