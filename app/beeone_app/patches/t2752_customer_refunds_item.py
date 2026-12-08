# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Predefined Cash Flow Item «Повернення коштів покупцям» for existing sites (T-2752).
Source of truth: docs/гроші/статті-руху-грошових-коштів.md, docs/гроші/видаток-з-каси.md (А4).

A refund to a customer (Cash / Bank Payment of the kind «Повернення покупцю») got «Оплата від покупців» by default,
an item for receipts only, so the document failed on save. The new payment item `customer_refunds` is its default now.

An item is looked up by `predefined_id`, so an existing one is never overwritten or duplicated. A user-made root item
with the same title, no `predefined_id`, not a group, not marked for deletion and the direction «Виплата» is adopted
(only its `predefined_id` is set). Any other root item with that title keeps its title; the new item then gets the
title with the suffix « (виплата)», because the title is unique within the parent.
Documents and their items are not changed. A repeated run changes nothing.
"""

import frappe

from beeone_app.money.data.cash_flow_items import PREDEFINED, PREDEFINED_T2752
from beeone_app.money.install import create_cash_flow_items

DOCTYPE = "Cash Flow Item"
SUFFIX = " (виплата)"


def _root_items(title):
    return frappe.get_all(
        DOCTYPE,
        filters={"title": title, "parent_item": ["in", ["", None]]},
        fields=["name", "is_group", "direction", "predefined_id", "deletion_mark"],
        order_by="code asc",
    )


def _ensure(predefined_id, title, direction, activity):
    if frappe.db.exists(DOCTYPE, {"predefined_id": predefined_id}):
        return
    rows = _root_items(title)
    for row in rows:
        if not row.predefined_id and not row.is_group and not row.deletion_mark and row.direction == direction:
            frappe.db.set_value(DOCTYPE, row.name, "predefined_id", predefined_id, update_modified=False)
            return
    if rows:
        doc = frappe.get_doc({
            "doctype": DOCTYPE,
            "title": title + SUFFIX,
            "is_group": 0,
            "direction": direction,
            "cash_flow_activity": activity,
            "predefined_id": predefined_id,
        })
        doc.flags.ignore_permissions = True
        doc.insert()


def execute():
    if not frappe.db.table_exists(DOCTYPE):
        return
    for predefined_id, title, direction, activity in PREDEFINED:
        if predefined_id in PREDEFINED_T2752:
            _ensure(predefined_id, title, direction, activity)
    create_cash_flow_items()  # creates only the predefined ids that are missing
