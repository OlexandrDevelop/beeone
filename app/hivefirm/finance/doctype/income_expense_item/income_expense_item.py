# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Income Expense Item hierarchical catalog (FIN-016)."""

import frappe
from frappe import _

from hivefirm.core.catalog import HiveFirmCatalog


ROOT_TITLE = "Статті доходів і витрат"


def descendants(name):
    """All descendants of an item (by parent_item, independent of lft/rgt)."""
    found, queue = [], [name]
    while queue:
        children = frappe.get_all("Income Expense Item", filters={"parent_item": ["in", queue]}, pluck="name")
        children = [c for c in children if c not in found and c != name]
        found.extend(children)
        queue = children
    return found


def is_used(name):
    """True when any document, register or catalog row refers to the item through a Link field."""
    fields = frappe.get_all(
        "DocField",
        filters={"fieldtype": "Link", "options": "Income Expense Item"},
        fields=["parent", "fieldname"],
    ) + frappe.get_all(
        "Custom Field",
        filters={"fieldtype": "Link", "options": "Income Expense Item"},
        fields=["dt as parent", "fieldname"],
    )
    for field in fields:
        if field.parent == "Income Expense Item":
            continue
        try:
            if frappe.db.exists(field.parent, {field.fieldname: name}):
                return True
        except Exception:  # virtual or not yet migrated DocType: no table, no references
            continue
    return False


class IncomeExpenseItem(HiveFirmCatalog):
    """Income and expense items: one tree catalog with an income/expense kind."""

    nsm_parent_field = "parent_item"

    def validate(self):
        super().validate()
        self.check_code_unique()
        self.check_title()
        self.check_parent()
        self.check_is_group_change()

    def check_code_unique(self):
        if not self.code:
            return
        filters = {"code": self.code}
        if not self.is_new():
            filters["name"] = ["!=", self.name]
        if frappe.db.exists("Income Expense Item", filters):
            frappe.throw(_("Код {0} вже використовується").format(self.code))

    def check_title(self):
        title = (self.title or "").strip()
        if not title:
            frappe.throw(_("Вкажіть найменування статті"))
        self.title = title
        rows = frappe.get_all(
            "Income Expense Item",
            filters={"parent_item": self.parent_item} if self.parent_item else {"parent_item": ["is", "not set"]},
            fields=["name", "title"],
        )
        for row in rows:
            if row.name != self.name and (row.title or "").strip().lower() == title.lower():
                group = (
                    frappe.db.get_value("Income Expense Item", self.parent_item, "title")
                    if self.parent_item
                    else ROOT_TITLE
                )
                frappe.throw(_("Стаття „{0}“ вже є в групі „{1}“").format(title, group))

    def check_parent(self):
        if not self.parent_item:
            return
        if not self.is_new() and (
            self.parent_item == self.name or self.parent_item in descendants(self.name)
        ):
            frappe.throw(_("Група не може бути власним нащадком"))
        if not frappe.db.get_value("Income Expense Item", self.parent_item, "is_group"):
            frappe.throw(_("Батьківська стаття має бути групою"))

    def check_is_group_change(self):
        if self.is_new():
            return
        before = self.get_doc_before_save()
        if before is None or int(before.is_group or 0) == int(self.is_group or 0):
            return
        if frappe.db.exists("Income Expense Item", {"parent_item": self.name}) or is_used(self.name):
            frappe.throw(_("Неможливо змінити ознаку групи"))

    def autoname(self):
        if not self.code:
            self.assign_code()
        self.name = self.code

    def before_insert(self):
        if not self.code:
            self.assign_code()

    def assign_code(self):
        codes = frappe.get_all(
            "Income Expense Item",
            filters={"code": ["is", "set"]},
            pluck="code",
            order_by="code desc",
            limit_page_length=50,
        )
        number = max([int(c) for c in codes if str(c).isdigit()] or [0]) + 1
        self.code = f"{number:09d}"
