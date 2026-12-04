# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Filter behaviour of the Cash Flow Report form (GRO-314, FND-004, FND-005).

Source of truth: docs/гроші/звіт-рух-грошових-коштів.md, "Параметри і відбори" (Поведінка).
The filters are a pseudo-document `Cash Flow Report`: organization, cash_kind, cash_account,
counterparty, cash_flow_item, include_transfers. The calculation is GRO-315.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change

DOCTYPE = "Cash Flow Report"
KIND_DOCTYPES = {"cash": "Cash Box", "bank": "Bank Account"}

MESSAGE_FOREIGN_ACCOUNT = "Каса/рахунок не належить вибраній організації"
MESSAGE_KIND_MISMATCH = "Каса/рахунок не відповідає типу грошових коштів"
MESSAGE_GROUP = "Виберіть елемент, а не групу"


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _set(doc, key, value):
    if isinstance(doc, dict):
        doc[key] = value
    else:
        setattr(doc, key, value)


def _account_ref(doc):
    """(kind, name) of the selected cash box / bank account, kind resolved from the record itself."""
    name = _get(doc, "cash_account")
    if not name:
        return None, None
    kind = _get(doc, "cash_kind")
    if kind in KIND_DOCTYPES and frappe.db.exists(KIND_DOCTYPES[kind], name):
        return kind, name
    for other, doctype in KIND_DOCTYPES.items():
        if frappe.db.exists(doctype, name):
            return other, name
    return None, name


def _account_organization(kind, name):
    if kind == "cash":
        return frappe.db.get_value("Cash Box", name, "organization")
    row = frappe.db.get_value("Bank Account", name, ["owner_type", "owner"], as_dict=True)
    if row and row.owner_type == "organization":
        return row.owner
    return None


def _accounts(kind, organization=None):
    """Names of the not-deleted cash boxes / bank accounts of the kind, of the organization when given."""
    filters = {"deletion_mark": 0}
    if kind == "cash":
        if organization:
            filters["organization"] = organization
        return frappe.get_all("Cash Box", filters=filters, pluck="name")
    if organization:
        filters.update({"owner_type": "organization", "owner": organization})
    return frappe.get_all("Bank Account", filters=filters, pluck="name")


def _matching_accounts(doc):
    kind = _get(doc, "cash_kind")
    organization = _get(doc, "organization")
    names = []
    for item in [kind] if kind in KIND_DOCTYPES else list(KIND_DOCTYPES):
        names.extend(_accounts(item, organization))
    return names


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """Clears the cash box / bank account that does not belong to the new organization."""
    organization = _get(doc, "organization")
    kind, name = _account_ref(doc)
    if not name or not organization:
        return
    if kind is None or _account_organization(kind, name) != organization:
        _set(doc, "cash_account", None)


@on_change(DOCTYPE, "cash_kind")
def on_change_cash_kind(doc, row=None):
    """Narrows cash_account to the kind: a selected record of another kind is cleared."""
    kind = _get(doc, "cash_kind")
    name = _get(doc, "cash_account")
    if not kind or not name:
        return
    if kind not in KIND_DOCTYPES or not frappe.db.exists(KIND_DOCTYPES[kind], name):
        _set(doc, "cash_account", None)


@on_change(DOCTYPE, "cash_account")
def on_change_cash_account(doc, row=None):
    """Sets an empty cash_kind from the selected record."""
    if _get(doc, "cash_kind") or not _get(doc, "cash_account"):
        return
    kind, name = _account_ref(doc)
    if kind and name:
        _set(doc, "cash_kind", kind)


@on_change(DOCTYPE, "cash_flow_item")
def on_change_cash_flow_item(doc, row=None):
    """A chosen group stands for all its elements; the other parameters are not changed."""


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    """The other parameters are not changed."""


@on_change(DOCTYPE, "include_transfers")
def on_change_include_transfers(doc, row=None):
    """Has no side effects: the other parameters stay as they are."""


@choice(DOCTYPE, "cash_account", message=MESSAGE_FOREIGN_ACCOUNT)
def choice_cash_account(doc, row=None):
    """Cash boxes / bank accounts of the chosen organization (all when empty) and kind, not marked for deletion."""
    return {"name": ["in", _matching_accounts(doc) or [""]]}


@choice(DOCTYPE, "organization", message="Організація недоступна")
def choice_organization(doc, row=None):
    """Organizations available to the user (row level security applies to the Link search itself)."""
    return {}


@choice(DOCTYPE, "counterparty", message="Контрагент недоступний")
def choice_counterparty(doc, row=None):
    """Counterparty elements only (groups excluded by choice_filters); the access group applies
    through the Counterparty permission query conditions of the Link search."""
    return {}


@choice(DOCTYPE, "cash_flow_item", message="Стаття руху недоступна", allow_groups=True)
def choice_cash_flow_item(doc, row=None):
    """Items of any depth, groups included (a group means its elements); deletion-marked ones are
    excluded by choice_filters (FND-005)."""
    return {}


def validate_account(filters):
    """Server check of cash_account against organization and cash_kind (call from execute)."""
    name = _get(filters, "cash_account")
    if not name:
        return filters
    kind, name = _account_ref(filters)
    if kind is None:
        frappe.throw(MESSAGE_KIND_MISMATCH)
    organization = _get(filters, "organization")
    if organization and _account_organization(kind, name) != organization:
        frappe.throw(MESSAGE_FOREIGN_ACCOUNT)
    selected = _get(filters, "cash_kind")
    if selected and selected != kind:
        frappe.throw(MESSAGE_KIND_MISMATCH)
    return filters


def validate_counterparty(filters):
    """Server check: the counterparty is an element, not a group; the user must be able to read it."""
    name = _get(filters, "counterparty")
    if not name:
        return filters
    if frappe.db.get_value("Counterparty", name, "is_group"):
        frappe.throw(MESSAGE_GROUP)
    if not frappe.has_permission("Counterparty", "read", doc=name):
        frappe.throw("Контрагент недоступний")
    return filters


def _item_set(item):
    """Elements of an item: the element itself, or all descendant elements of a group at any depth."""
    from beeone_app.money.report.cash_flow_report.cash_flow_report import expand_item_group

    return expand_item_group(item)


def get_item_set(filters):
    """Cash flow items the report selects, as a list of names.

    A group is expanded recursively into its elements; the `opening_balance` item is always
    excluded, `transfer` only enters when include_transfers is set.
    """
    from beeone_app.money.data.cash_flow_items import get_predefined

    item = _get(filters, "cash_flow_item")
    if item:
        items = _item_set(item)
    else:
        items = frappe.get_all(
            "Cash Flow Item", filters={"is_group": 0, "deletion_mark": 0}, pluck="name"
        )
    excluded = set()
    try:
        excluded.add(get_predefined("opening_balance"))
    except KeyError:
        pass
    if not int(_get(filters, "include_transfers", 0) or 0):
        try:
            excluded.add(get_predefined("transfer"))
        except KeyError:
            pass
    return [name for name in items if name not in excluded]


def validate_params(filters):
    """All server checks of the parameters of this form (call from execute)."""
    validate_account(filters)
    validate_counterparty(filters)
    return filters
