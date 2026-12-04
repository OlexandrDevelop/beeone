# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Field behaviour of the Income Expense Item form (FIN-531, FND-004).

Source of truth: docs/фінанси/статті-доходів-і-витрат.md, "Поведінка полів › Шапка"
(code, title, is_group, parent_item). Checks on save and their texts are FIN-533…FIN-535;
type, class, distribution, account and element behaviour is FIN-532.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create
from beeone_app.finance.data.income_expense_items import EXPENSE_ACCOUNT, EXPENSE_ELEMENTS, INCOME_ACCOUNT

DOCTYPE = "Income Expense Item"
DEFAULT_KIND = "expense"
CODE_DIGITS = 9
COPY_KEPT = ("is_group", "parent_item", "item_kind", "expense_class")
DEFAULT_CLASS = "direct"
DEFAULT_DISTRIBUTION = "by_revenue"
DEFAULT_ELEMENT = EXPENSE_ELEMENTS[-1]  # "Інші операційні витрати"
ELEMENT_CLASSES = ("direct", "indirect")
PREDEFINED_READ_ONLY = ("item_kind", "expense_class", "management_account", "expense_element")
GROUP_CLEARED = ("expense_class", "distribution_method", "management_account", "expense_element")


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def next_code():
    """Next code: the largest numeric code + 1, padded with zeros to 9 digits."""
    codes = frappe.get_all(DOCTYPE, pluck="code")
    numbers = [int(c) for c in codes if c and str(c).isdigit()]
    return str(max(numbers, default=0) + 1).zfill(CODE_DIGITS)


def _group_kind(group):
    if not group:
        return None
    return frappe.db.get_value(DOCTYPE, group, "item_kind") or None


def _account(code):
    """Management account by its code (the name of a Management Account may differ from the code)."""
    return frappe.db.get_value("Management Account", {"code": code}, "name") or frappe.db.get_value(
        "Management Account", code, "name"
    )


def _fill_expense_defaults(doc):
    doc.expense_class = DEFAULT_CLASS
    doc.management_account = _account(EXPENSE_ACCOUNT)
    doc.expense_element = DEFAULT_ELEMENT


@on_create(DOCTYPE)
def on_create_item(doc):
    """parent_item is the current list group passed as the create parameter; 'Create group' sets is_group = 1."""
    doc.code = next_code()
    doc.title = None
    if doc.is_group is None:
        doc.is_group = 0
    doc.item_kind = _group_kind(_get(doc, "parent_item")) or DEFAULT_KIND
    doc.deletion_mark = 0
    if not _get(doc, "is_group") and doc.item_kind == DEFAULT_KIND:
        _fill_expense_defaults(doc)
    elif not _get(doc, "is_group"):
        doc.management_account = _account(INCOME_ACCOUNT)


@on_copy(DOCTYPE)
def on_copy_item(doc, source):
    for field in COPY_KEPT:
        doc.set(field, _get(source, field))
    doc.code = next_code()
    doc.title = f"{_get(source, 'title', '')} (копія)"
    doc.predefined_id = None
    doc.deletion_mark = 0


@on_change(DOCTYPE, "is_group")
def on_change_is_group(doc, row=None):
    """A group keeps item_kind (hidden in the form; it gives the inheritance), other item fields are cleared."""
    if _get(doc, "is_group"):
        for field in GROUP_CLEARED:
            doc.set(field, None)


@on_change(DOCTYPE, "parent_item")
def on_change_parent_item(doc, row=None):
    if not _get(doc, "item_kind"):
        kind = _group_kind(_get(doc, "parent_item"))
        if kind:
            doc.item_kind = kind


@on_change(DOCTYPE, "item_kind")
def on_change_item_kind(doc, row=None):
    if _get(doc, "is_group"):
        return
    if _get(doc, "item_kind") == "income":
        for field in ("expense_class", "distribution_method", "expense_element"):
            doc.set(field, None)
        doc.management_account = _account(INCOME_ACCOUNT)
    elif _get(doc, "item_kind") == "expense":
        _fill_expense_defaults(doc)


@on_change(DOCTYPE, "expense_class")
def on_change_expense_class(doc, row=None):
    if _get(doc, "is_group"):
        return
    expense_class = _get(doc, "expense_class")
    if expense_class == "indirect":
        if not _get(doc, "distribution_method"):
            doc.distribution_method = DEFAULT_DISTRIBUTION
    else:
        doc.distribution_method = None
    if expense_class in ELEMENT_CLASSES:
        if not _get(doc, "expense_element"):
            doc.expense_element = DEFAULT_ELEMENT
    else:
        doc.expense_element = None


@choice(DOCTYPE, "parent_item", message="Батьківська стаття має бути групою")
def parent_item_choice(doc, row=None):
    """Only groups not marked for deletion; not the item itself or its descendants."""
    from beeone_app.finance.doctype.income_expense_item.income_expense_item import descendants

    filters = {"is_group": 1, "deletion_mark": 0}
    name = _get(doc, "name")
    if name and frappe.db.exists(DOCTYPE, name):
        filters["name"] = ["not in", [name, *descendants(name)]]
    return filters


@choice(DOCTYPE, "management_account", message="Рахунок „{значення}“ не призначений для доходів і витрат")
def management_account_choice(doc, row=None):
    """Result-type, non-group, on-balance accounts: 60 for income, 70 for expense."""
    prefix = "60" if _get(doc, "item_kind") == "income" else "70"
    return {
        "account_type": "result",
        "is_group": 0,
        "off_balance": 0,
        "deletion_mark": 0,
        "code": ["like", f"{prefix}%"],
    }


def visible_fields(doc):
    """Dependent fields shown for the current type and class; returned with field_changed as `visible`."""
    visible = set()
    if _get(doc, "is_group") or _get(doc, "item_kind") != "expense":
        return visible
    visible.add("expense_class")
    expense_class = _get(doc, "expense_class")
    if expense_class == "indirect":
        visible.add("distribution_method")
    if expense_class in ELEMENT_CLASSES:
        visible.add("expense_element")
    return visible


def _is_saved(doc):
    name = _get(doc, "name")
    return bool(name) and bool(frappe.db.exists(DOCTYPE, name))


def field_state(doc, field):
    """Availability of a header field for the form: {"read_only": bool, "hidden": bool}."""
    read_only = hidden = False
    predefined = bool(_get(doc, "predefined_id"))
    if field in ("code", "predefined_id"):
        read_only = True
    elif field == "is_group":
        read_only = _is_saved(doc)
    elif field == "parent_item":
        read_only = predefined
    elif field == "item_kind":
        hidden = bool(_get(doc, "is_group"))
        read_only = predefined
    elif field in PREDEFINED_READ_ONLY:
        read_only = predefined
    if field in ("expense_class", "distribution_method", "expense_element"):
        hidden = field not in visible_fields(doc)
    if field == "management_account":
        hidden = bool(_get(doc, "is_group"))
    return {"read_only": read_only, "hidden": hidden}
