# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Print Form Setting (Налаштування друкованих форм): one record per (user, document type) (KOM-018).

Rendering, menus and batch printing belong to KOM-174…KOM-176.
"""

import frappe
from frappe import _
from frappe.model.document import Document

ADMIN_ROLE = "Адміністратор"
MAX_COPIES = 20


def _is_admin(user) -> bool:
    return user == "Administrator" or ADMIN_ROLE in frappe.get_roles(user)


def has_permission(doc, ptype=None, user=None, **kwargs):
    """Admin: all. Others: change only the own record; read own and general ones."""
    user = user or frappe.session.user
    if _is_admin(user):
        return True
    owner = doc.get("user") or None
    if ptype in (None, "read"):
        return owner in (None, user)
    if ptype == "create" and not doc.get("ref_doctype") and not owner:
        return True
    return owner == user


def permission_query_conditions(user=None, **kwargs):
    user = user or frappe.session.user
    if _is_admin(user):
        return ""
    return (
        f"(`tabPrint Form Setting`.`user` = {frappe.db.escape(user)} "
        "or coalesce(`tabPrint Form Setting`.`user`, '') = '')"
    )


def signature_available(organization=None) -> bool:
    """True when the organization has both the signature and the stamp image uploaded."""
    if not organization:
        return False
    values = frappe.db.get_value("Organization", organization, ["signature_image", "stamp_image"], as_dict=True)
    return bool(values and values.signature_image and values.stamp_image)


def standard_format(ref_doctype=None):
    """The first (by name) enabled standard print form of the document type, or None."""
    if not ref_doctype:
        return None
    from beeone_app.company.printing import main_format

    found = frappe.get_all(
        "Print Format",
        filters={"doc_type": ref_doctype, "standard": "Yes", "disabled": 0},
        order_by="name asc",
        pluck="name",
    )
    main = main_format(ref_doctype)
    if main in found:
        return main
    return found[0] if found else None


class PrintFormSetting(Document):
    """User parameters of print forms of one document type."""

    def autoname(self):
        self.name = f"{self.user or 'ALL'}:{self.ref_doctype}"

    def validate(self):
        self.validate_ref_doctype()
        self.validate_owner()
        self.validate_unique_pair()
        self.validate_copies()
        self.validate_formats()
        self.validate_language()

    def validate_ref_doctype(self):
        if not self.ref_doctype:
            frappe.throw(_("Field is not filled: Document type"), frappe.MandatoryError)

    def validate_language(self):
        if self.print_language and not frappe.db.get_value("Language", self.print_language, "enabled"):
            frappe.throw(
                _("Language '{0}' is not available for printing").format(self.print_language), frappe.ValidationError
            )

    def validate_owner(self):
        user = frappe.session.user
        if _is_admin(user):
            return
        if not self.user:
            frappe.throw(_("General settings are changed only by the administrator"), frappe.PermissionError)
        if self.user != user:
            frappe.throw(_("Settings of another user cannot be changed"), frappe.PermissionError)

    def validate_unique_pair(self):
        if not self.is_new():
            return
        if frappe.db.exists(self.doctype, f"{self.user or 'ALL'}:{self.ref_doctype}"):
            frappe.throw(_("Setting already exists"), frappe.ValidationError)

    def validate_copies(self):
        if not 1 <= (self.copies or 0) <= MAX_COPIES:
            frappe.throw(_("Copies must be from 1 to {0}").format(MAX_COPIES), frappe.ValidationError)
        for row in self.batch_formats or []:
            if not 1 <= (row.copies or 0) <= MAX_COPIES:
                frappe.throw(_("Copies must be from 1 to {0}").format(MAX_COPIES), frappe.ValidationError)

    def _check_format(self, print_format):
        doc_type = frappe.db.get_value("Print Format", print_format, "doc_type")
        if doc_type != self.ref_doctype:
            frappe.throw(
                _("Print form '{0}' does not belong to document '{1}'").format(print_format, self.ref_doctype),
                frappe.ValidationError,
            )

    def validate_formats(self):
        if self.default_print_format:
            self._check_format(self.default_print_format)
        seen = set()
        for row in self.batch_formats or []:
            if not row.print_format:
                frappe.throw(_("Field is not filled: Form"), frappe.MandatoryError)
            if row.print_format in seen:
                frappe.throw(_("Print form '{0}' is specified twice").format(row.print_format), frappe.ValidationError)
            seen.add(row.print_format)
            self._check_format(row.print_format)
