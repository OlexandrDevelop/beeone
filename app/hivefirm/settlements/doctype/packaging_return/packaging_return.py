# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Packaging Return document (VZR-032, VZR-033): structure, numbering, total, rights by kind,
the amount of the return (A1) and the checks on save and posting.

The movements are added by later tasks (docs/взаєморозрахунки/повернення-тари.md).
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import flt, formatdate

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for
from hivefirm.settlements import packaging

DEFAULT_PREFIX = "ПТ"

# the roles that work with every kind, and the role of each kind (Менеджер із закупівель / Менеджер з продажу)
ALL_KIND_ROLES = ("Бухгалтер-обліковець", "Керівник", "Адміністратор", "System Manager")
KIND_ROLES = {"to_supplier": "Закупівельник", "from_customer": "Менеджер з продажу"}

# the direction of the register «Returnable Packaging» of each kind
DIRECTIONS = {"to_supplier": "counterparty_at_us", "from_customer": "ours_at_counterparty"}


def check_kind_right(doc):
    """Only the accountant (and heads) work with both kinds, the managers only with their own kind."""
    roles = set(frappe.get_roles())
    if roles.intersection(ALL_KIND_ROLES) or KIND_ROLES.get(doc.operation_kind) in roles:
        return
    frappe.throw(_("Недостатньо прав для виду операції „{0}“").format(_(doc.operation_kind)), frappe.PermissionError)


def direction_of(kind):
    return DIRECTIONS.get(kind or "from_customer")


def _round(value, places=2):
    """Commercial rounding (half up), as in the amounts of HiveBooks."""
    return float(Decimal(str(value)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP))


def _value(row, key):
    return row.get(key) if hasattr(row, "get") else getattr(row, key, None)


def _key_filters(doc, **extra):
    filters = {"direction": direction_of(doc.get("operation_kind")), "counterparty": doc.get("counterparty")}
    for fieldname in ("organization", "contract"):
        if doc.get(fieldname):
            filters[fieldname] = doc.get(fieldname)
    filters.update(extra)
    return filters


def register_balances(doc):
    """{item: [quantity, amount]} of the register on the date of `doc`; a draft has no movements of its own yet."""
    if not (doc.get("counterparty") and doc.get("posting_date")):
        return {}
    rows = packaging.balances(at=doc.get("posting_date"), filters=_key_filters(doc), group_by=["item"])
    result = {}
    for row in rows:
        quantity, amount = flt(row.get("quantity"), 3), flt(row.get("amount"), 2)
        result[row.get("item")] = [quantity, amount]
    return result


def recalc_amounts(doc):
    """A1: `amount` and `price` of the rows from the register balance; rows of one item take the balance in turn."""
    left = register_balances(doc)
    for row in doc.get("packaging") or []:
        quantity = flt(_value(row, "quantity"), 3)
        balance = left.get(_value(row, "item"))
        if not balance or quantity <= 0 or balance[0] <= 0:
            amount = 0.0
        elif abs(quantity - balance[0]) < packaging.QUANTITY_EPSILON:
            amount = balance[1]
        else:
            amount = _round(balance[1] * quantity / balance[0])
        row.amount = flt(amount, 2)
        row.price = _round(amount / quantity) if quantity > 0 else 0.0
        if balance:
            balance[0] -= quantity
            balance[1] = flt(balance[1] - amount, 2)
    doc.total_amount = flt(sum(flt(row.amount) for row in doc.get("packaging") or []), 2)


def _item_title(item):
    return frappe.db.get_value("Item", item, "item_name") or item


def check_contract(doc):
    """The contract must be the contract of the counterparty and the organization with packaging left in the direction."""
    contract = doc.get("contract")
    if not contract:
        return
    values = frappe.db.get_value("Counterparty Contract", contract, ["counterparty", "organization"], as_dict=True)
    fits = bool(values) and values.counterparty == doc.counterparty
    if fits and values.organization and doc.organization:
        fits = values.organization == doc.organization
    if fits:
        rows = packaging.balances(at=doc.get("posting_date"), filters=_key_filters(doc), group_by=["item"])
        fits = any(flt(row.get("quantity"), 3) > 0 for row in rows)
    if not fits:
        frappe.throw(_("Договір {0} не підходить до цього документа").format(contract), frappe.ValidationError)


def check_warehouse(doc):
    warehouse = doc.get("warehouse")
    if not warehouse or not frappe.get_meta("Business Unit").has_field("organization"):
        return
    owner = frappe.db.get_value("Business Unit", warehouse, "organization")
    if owner and doc.organization and owner != doc.organization:
        frappe.throw(_("Склад {0} належить іншій організації").format(warehouse), frappe.ValidationError)


def check_rows(doc):
    for row in doc.get("packaging") or []:
        number = row.get("idx")
        if row.get("item"):
            item_type, is_group = frappe.db.get_value("Item", row.item, ["item_type", "is_group"]) or (None, 0)
            if is_group or item_type != "stock":
                frappe.throw(
                    _("Тара, рядок {0}: {1} не є запасом").format(number, _item_title(row.item)), frappe.ValidationError
                )
        if flt(row.get("quantity")) <= 0:
            frappe.throw(_("Тара, рядок {0}: кількість має бути більше нуля").format(number), frappe.ValidationError)


def check_quantities(doc):
    """On posting: the quantity of each packaging does not exceed the balance of the counterparty."""
    returned = {}
    for row in doc.get("packaging") or []:
        returned[row.item] = returned.get(row.item, 0.0) + flt(row.quantity, 3)
    left = register_balances(doc)
    for item, quantity in returned.items():
        have = left.get(item, [0.0, 0.0])[0]
        if quantity > have + packaging.QUANTITY_EPSILON:
            frappe.throw(
                _("Тару {0} повертають у кількості {1}, а в контрагента {2}: {3}").format(
                    _item_title(item),
                    packaging._number(quantity),
                    frappe.db.get_value("Counterparty", doc.counterparty, "counterparty_name") or doc.counterparty,
                    packaging._number(have),
                ),
                frappe.ValidationError,
            )


class PackagingReturn(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def get_title(self):
        return f"Повернення тари {self.name} від {formatdate(self.posting_date, 'dd.mm.yyyy')}"

    def validate(self):
        check_kind_right(self)
        check_contract(self)
        check_warehouse(self)
        check_rows(self)
        recalc_amounts(self)

    def before_submit(self):
        check_kind_right(self)
        if not self.get("packaging"):
            frappe.throw(_("Заповніть табличну частину „Тара“"), frappe.ValidationError)
        check_quantities(self)
