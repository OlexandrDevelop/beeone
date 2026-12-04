# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Typical reads of the «Sales Register» and the uncosted-cost warning (PRD-155).

Source: docs/продажі/регістр-продажі.md (Контроль, Типові запити). The sales report, the gross profit report, the
counterparty dossier, discount cards and the manager monitor read the register here. All reads go through
`frappe.get_list`, so the row-level rights (organizations, counterparty groups, warehouses) are applied.
"""

import frappe

REGISTER = "Sales Register"
COST_RIGHT = "Бачити собівартість"
COST_WARNING = "Собівартість не розрахована — виконайте закриття місяця"
DIMENSIONS = (
    "organization",
    "sales_document",
    "counterparty",
    "contract",
    "customer_order",
    "item",
    "item_variant",
    "batch",
    "warehouse",
    "department",
    "responsible",
    "business_line",
    "discount_card",
    "currency",
)
RESOURCES = ("qty", "amount", "vat_amount", "discount_amount", "cost", "amount_currency")


def _num(value) -> float:
    return float(value or 0)


def _can_see_cost(user=None) -> bool:
    user = user or frappe.session.user
    return user == "Administrator" or COST_RIGHT in frappe.get_roles(user)


def _period_filters(date_from, date_to) -> list:
    filters = []
    if date_from:
        filters.append([REGISTER, "posting_date", ">=", frappe.utils.getdate(date_from)])
    if date_to:
        filters.append([REGISTER, "posting_date", "<=", frappe.utils.getdate(date_to)])
    return filters


def _dimension_filters(filters) -> list:
    result = []
    for field, value in (filters or {}).items():
        if field not in DIMENSIONS:
            frappe.throw(frappe._("{0} is not a dimension of register {1}").format(field, REGISTER))
        if isinstance(value, (list, tuple, set)):
            result.append([REGISTER, field, "in", list(value)])
        else:
            result.append([REGISTER, field, "=", value])
    return result


def turnover(filters, group_by=None, date_from=None, date_to=None) -> list[dict]:
    """Sums of `qty`, `amount`, `vat_amount`, `discount_amount`, `cost`, `amount_currency` for the period (both
    days included) by the dimensions of `group_by`.

    `filters` is a dict by dimensions (a value or a list of values; the expansion of the `item` and
    `counterparty` groups is done by the caller). Returns, with the minus of returns, a row per group (one row
    without `group_by`). A user without the right «Бачити собівартість» gets `cost = None`.
    """
    group_by = list(group_by or ())
    unknown = [f for f in group_by if f not in DIMENSIONS]
    if unknown:
        frappe.throw(frappe._("{0} cannot be a grouping of register {1}").format(", ".join(unknown), REGISTER))
    frappe.has_permission(REGISTER, "read", throw=True)

    condition = [*_dimension_filters(filters), *_period_filters(date_from, date_to)]
    rows = frappe.get_list(
        REGISTER,
        filters=condition,
        fields=[*group_by, *[{"SUM": f, "as": f} for f in RESOURCES]],
        group_by=", ".join(group_by) or None,
        limit_page_length=0,
    )
    see_cost = _can_see_cost()
    result = []
    for row in rows:
        item = {f: row.get(f) for f in group_by}
        for field in RESOURCES:
            item[field] = _num(row.get(field))
        if not see_cost:
            item["cost"] = None
        result.append(item)
    if not group_by and not result:
        result.append({**dict.fromkeys(RESOURCES, 0.0), **({} if see_cost else {"cost": None})})
    return result


def amount_with_vat(row) -> float:
    """Amount with VAT: `amount` + `vat_amount` (the register has no separate resource, `vat_amount` is the
    difference, as in 1C:UNF)."""
    return _num(row.get("amount")) + _num(row.get("vat_amount"))


def gross_profit(row) -> float:
    """`amount` − `cost`."""
    return _num(row.get("amount")) - _num(row.get("cost"))


def uncosted_rows(rows) -> list:
    """The rows with `cost` = 0 and `amount` ≠ 0 (the cost is filled by the month closing)."""
    return [row for row in rows if _num(row.get("cost")) == 0 and _num(row.get("amount")) != 0]


def cost_warning(rows) -> str | None:
    """The warning text when some row has no calculated cost, otherwise None."""
    return COST_WARNING if uncosted_rows(rows) else None


def card_purchases(discount_card, date_from, date_to) -> float:
    """Σ `amount` of the discount card for the period, returns (negative, written with the card of the base
    document) included; rows without a card are not counted."""
    if not discount_card:
        return 0.0
    rows = turnover({"discount_card": discount_card}, date_from=date_from, date_to=date_to)
    return _num(rows[0]["amount"])


def last_sale_date(counterparty):
    """The date of the last register row of the counterparty with `qty` > 0, or None."""
    frappe.has_permission(REGISTER, "read", throw=True)
    rows = frappe.get_list(
        REGISTER,
        filters=[[REGISTER, "counterparty", "=", counterparty], [REGISTER, "qty", ">", 0]],
        fields=[{"MAX": "posting_date", "as": "last_date"}],
        limit_page_length=0,
    )
    value = rows[0].get("last_date") if rows else None
    return frappe.utils.getdate(value) if value else None
