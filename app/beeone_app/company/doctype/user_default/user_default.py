# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""User Default (Налаштування користувачів): one record per user (KOM-016).

Fills (KOM-161), cascade and copying (KOM-162) and reference checks (KOM-163).
"""

import frappe
from frappe import _
from frappe.model.document import Document

ADMIN_ROLE = "Адміністратор"
WAREHOUSE_TYPES = ("warehouse", "retail_store")


def _title(doctype, name):
    meta = frappe.get_meta(doctype)
    field = meta.title_field
    return (frappe.db.get_value(doctype, name, field) if field else None) or name


def permitted_names(user, doctype):
    """Records of the doctype the user may use by User Permission; None when not restricted."""
    if not user or user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get(doctype)
    return [entry.get("doc") for entry in entries] if entries else None


def _sees_all(user) -> bool:
    return user == "Administrator" or ADMIN_ROLE in frappe.get_roles(user)


def has_permission(doc, ptype=None, user=None, **kwargs):
    """Every user works with the own record; foreign records are for the administrator."""
    user = user or frappe.session.user
    if _sees_all(user):
        return True
    return (doc.get("user") or None) == user


def permission_query_conditions(user=None, **kwargs):
    user = user or frappe.session.user
    if _sees_all(user):
        return ""
    return f"`tabUser Default`.`user` = {frappe.db.escape(user)}"


class UserDefault(Document):
    """Main values for new documents, one row per user."""

    def validate(self):
        self.check_user()
        self.check_organization()
        self.check_units()
        self.check_cash_box_and_bank_account()
        self.check_price_types()
        self.check_currency()
        self.check_pos_only()

    def _changed(self, fieldname) -> bool:
        before = self.get_doc_before_save()
        return self.is_new() or not before or before.get(fieldname) != self.get(fieldname)

    def check_user(self):
        if not self.user:
            frappe.throw(_("User is not specified"), frappe.ValidationError)
        if not self.is_new() and self.user != self.name:
            frappe.throw(_("User cannot be changed"), frappe.ValidationError)
        if not _sees_all(frappe.session.user) and self.user != frappe.session.user:
            frappe.throw(
                _("Insufficient permissions to change settings of another user"), frappe.PermissionError
            )
        if self.is_new() and frappe.db.exists(self.doctype, self.user):
            frappe.throw(_("Settings already exist for user {0}").format(self.user), frappe.ValidationError)

    def check_organization(self):
        if not self.organization:
            return
        allowed = permitted_names(self.user, "Organization")
        if allowed is not None and self.organization not in allowed:
            frappe.throw(
                _("Organization {0} is not available to user {1}").format(
                    _title("Organization", self.organization), self.user
                ),
                frappe.ValidationError,
            )
        if self._changed("organization") and frappe.db.get_value("Organization", self.organization, "deletion_mark"):
            frappe.throw(_("Item {0} is marked for deletion").format(_title("Organization", self.organization)))

    def check_units(self):
        if self.warehouse and self._changed("warehouse"):
            unit_type = frappe.db.get_value("Business Unit", self.warehouse, "unit_type")
            if unit_type not in WAREHOUSE_TYPES:
                frappe.throw(
                    _("Business unit {0} is not a warehouse").format(_title("Business Unit", self.warehouse)),
                    frappe.ValidationError,
                )
            allowed = permitted_names(self.user, "Business Unit")
            if allowed is not None and self.warehouse not in allowed:
                frappe.throw(
                    _("Warehouse {0} is not available to user {1}").format(
                        _title("Business Unit", self.warehouse), self.user
                    ),
                    frappe.ValidationError,
                )
        if self.department and self._changed("department"):
            if frappe.db.get_value("Business Unit", self.department, "unit_type") != "department":
                frappe.throw(
                    _("Business unit {0} is not a department").format(_title("Business Unit", self.department)),
                    frappe.ValidationError,
                )

    def check_cash_box_and_bank_account(self):
        if not self.organization:
            return
        if self.cash_box and frappe.db.get_value("Cash Box", self.cash_box, "organization") != self.organization:
            frappe.throw(
                _("Cash box {0} does not belong to organization {1}").format(
                    _title("Cash Box", self.cash_box), _title("Organization", self.organization)
                ),
                frappe.ValidationError,
            )
        if self.bank_account:
            values = frappe.db.get_value("Bank Account", self.bank_account, ["owner_type", "owner"], as_dict=True)
            if not values or values.owner_type != "organization" or values.owner != self.organization:
                frappe.throw(
                    _("Bank account {0} does not belong to organization {1}").format(
                        _title("Bank Account", self.bank_account), _title("Organization", self.organization)
                    ),
                    frappe.ValidationError,
                )

    def check_price_types(self):
        for fieldname in ("sale_price_type", "purchase_price_type"):
            value = self.get(fieldname)
            if value and self._changed(fieldname) and frappe.db.get_value("Price Type", value, "disabled"):
                frappe.throw(
                    _("Price type {0} is marked for deletion").format(_title("Price Type", value)),
                    frappe.ValidationError,
                )

    def check_pos_only(self):
        _check_pos_only(self)

    def check_currency(self):
        from beeone_app.company.settings import get_setting, is_enabled

        if self.currency and not is_enabled("use_multi_currency") and self.currency != get_setting("accounting_currency"):
            frappe.throw(
                _("Multicurrency is off: specify the accounting currency or leave the field empty"),
                frappe.ValidationError,
            )


POS_ONLY_ROLES = {"Адміністратор", "Керівник", "System Manager"}


def _check_pos_only(doc):
    """ROZ-302, docs/компанія/налаштування-користувачів.md «Робоче місце касира»."""
    from beeone_app.company.settings import get_setting

    before = None if doc.is_new() else doc.get_doc_before_save()
    changed = bool(doc.get("pos_only")) != bool(before.get("pos_only") if before else 0)
    if not changed:
        return
    if frappe.session.user != "Administrator" and not POS_ONLY_ROLES.intersection(frappe.get_roles()):
        frappe.throw(_("Недостатньо прав для зміни режиму касира"), frappe.PermissionError)
    if not doc.get("pos_only"):
        return
    if not get_setting("use_retail"):
        frappe.throw(_("Роздріб вимкнено в налаштуваннях обліку"))
    if not doc.get("organization"):
        orgs = frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name", limit=2, ignore_permissions=True)
        if len(orgs) != 1:
            frappe.throw(_("Вкажіть основну організацію користувача"))


def ask_price_refill(user=None) -> bool:
    """Whether documents ask «Перезаповнити ціни?» for the user; no record means yes."""
    user = user or frappe.session.user
    value = frappe.db.get_value("User Default", user, "ask_price_refill") if frappe.db.exists("User Default", user) else 1
    return bool(value)


@frappe.whitelist()
def copy_user_defaults(source_user, target_user):
    """Create the record of target_user with the values of source_user (administrator or the target user only)."""
    from beeone_app.company.doctype.user_default.user_default_form import COPY_FIELDS

    if not _sees_all(frappe.session.user) and frappe.session.user != target_user:
        frappe.throw(_("Insufficient permissions to copy settings"), frappe.PermissionError)
    if not target_user or not frappe.db.get_value("User", target_user, "enabled"):
        frappe.throw(_("User {0} is not active").format(target_user), frappe.ValidationError)
    if frappe.db.exists("User Default", target_user):
        frappe.throw(_("Settings already exist for user {0}").format(target_user), frappe.ValidationError)
    if not source_user or not frappe.db.exists("User Default", source_user):
        frappe.throw(_("User {0} has no settings").format(source_user), frappe.ValidationError)
    source = frappe.get_doc("User Default", source_user)
    target = frappe.new_doc("User Default")
    target.user = target_user
    for field in COPY_FIELDS:
        target.set(field, source.get(field))
    target.insert(ignore_permissions=True)
    return target.name
