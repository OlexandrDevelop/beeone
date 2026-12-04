# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Income Expense Item hierarchical catalog (FIN-016)."""

import frappe
from frappe import _

from beeone_app.core.catalog import HiveFirmCatalog
from beeone_app.finance.data.income_expense_items import EXPENSE_ELEMENTS


ROOT_TITLE = "Статті доходів і витрат"
KIND_LABELS = {"income": "Доходи", "expense": "Витрати"}
ACCOUNT_PREFIXES = {"income": "60", "expense": "70"}
PREDEFINED_FROZEN = (
    "item_kind",
    "expense_class",
    "management_account",
    "expense_element",
    "predefined_id",
    "is_group",
    "parent_item",
)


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
        self.protect_predefined()
        self.check_deletion_mark()
        self.check_code_unique()
        self.check_title()
        self.check_parent()
        self.check_is_group_change()
        if not self.is_group:
            self.check_kind()
            self.check_expense_class()
            self.check_distribution()
            self.check_management_account()
            self.check_expense_element()

    def protect_predefined(self):
        """A predefined item keeps its type, class, account, element, group flag and parent; only the title changes."""
        if self.is_new():
            return
        before = self.get_doc_before_save()
        if before is None or not before.predefined_id:
            return
        for field in PREDEFINED_FROZEN:
            if self.get(field) != before.get(field):
                self.set(field, before.get(field))

    def check_deletion_mark(self):
        if not self.deletion_mark:
            return
        before = None if self.is_new() else self.get_doc_before_save()
        if before is not None and before.deletion_mark:
            return
        if self.predefined_id or (before is not None and before.predefined_id):
            frappe.throw(_("Предвизначену статтю видаляти не можна"))
        if self.is_group and not self.is_new() and descendants(self.name):
            from beeone_app.core.forms import confirm

            confirm(_("Позначити також підлеглі?"), "mark_children")
            self.flags.mark_children = True

    def on_update(self):
        if not self.flags.get("mark_children"):
            return
        for child in descendants(self.name):
            if not frappe.db.get_value("Income Expense Item", child, "predefined_id"):
                frappe.db.set_value("Income Expense Item", child, "deletion_mark", 1)

    def on_trash(self):
        if self.predefined_id:
            frappe.throw(_("Предвизначену статтю видаляти не можна"))
        if is_used(self.name):
            frappe.throw(
                _("Статтю „{0}“ використано, видалити не можна; позначте на видалення").format(self.title)
            )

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

    def check_kind(self):
        if not self.item_kind:
            frappe.throw(_("Вкажіть тип статті"))
        if self.is_new():
            return
        before = self.get_doc_before_save()
        if before is None or not before.item_kind or before.item_kind == self.item_kind:
            return
        if is_used(self.name):
            frappe.throw(
                _("Стаття „{0}“ використана як {1}").format(
                    before.title, _(KIND_LABELS.get(before.item_kind, before.item_kind))
                )
            )

    def check_expense_class(self):
        if self.item_kind == "income":
            self.expense_class = None
            self.distribution_method = None
            self.expense_element = None
        elif not self.expense_class:
            frappe.throw(_("Вкажіть вид витрат"))

    def check_distribution(self):
        if self.expense_class == "indirect":
            if not self.distribution_method:
                frappe.throw(_("Вкажіть спосіб розподілу непрямих витрат"))
        else:
            self.distribution_method = None

    def check_management_account(self):
        if not self.management_account:
            frappe.throw(_("Вкажіть рахунок управлінського обліку"))
        account = frappe.db.get_value(
            "Management Account",
            self.management_account,
            ["code", "account_type", "is_group", "off_balance"],
            as_dict=True,
        )
        code = (account.code if account else None) or self.management_account
        prefix = ACCOUNT_PREFIXES[self.item_kind]
        if (
            not account
            or account.is_group
            or account.off_balance
            or account.account_type != "result"
            or not str(code).startswith(prefix)
        ):
            frappe.throw(_("Рахунок „{0}“ не призначений для доходів і витрат").format(code))

    def check_expense_element(self):
        if self.expense_class not in ("direct", "indirect"):
            return
        if not self.expense_element:
            frappe.throw(_("Вкажіть елемент операційних витрат"))
        if self.expense_element not in EXPENSE_ELEMENTS:
            frappe.throw(_("Елемент витрат „{0}“ не входить до переліку").format(self.expense_element))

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
