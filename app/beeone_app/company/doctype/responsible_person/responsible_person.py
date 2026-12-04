# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Responsible Person (Відповідальні особи організацій) catalog (KOM-014)."""

import frappe
from frappe import _
from frappe.utils import formatdate, getdate, nowdate
from beeone_app.company import enums
from beeone_app.company.settings import is_enabled
from beeone_app.company.utils import next_code
from beeone_app.core.catalog import HiveFirmCatalog


MIN_VALID_FROM = "2000-01-01"
PAST_PERIOD_ROLES = {"Адміністратор", "Керівник"}


def short_signature(person_name):
    """"Іваненко Іван Іванович" -> "Іваненко І. І."; one word is returned as is."""
    words = (person_name or "").split()
    if len(words) < 2:
        return " ".join(words)
    initials = " ".join(f"{word[0].upper()}." for word in words[1:])
    return f"{words[0]} {initials}"


class ResponsiblePerson(HiveFirmCatalog):
    def autoname(self):
        self.code = self.code or next_code(self.doctype, digits=9)
        self.name = self.code

    def validate(self):
        self._check_organization_access()
        self._check_required()
        self._check_code()
        self._check_valid_from()
        self._check_person_name()
        self._check_unique()
        self._check_employee()
        self._check_vat_kind()
        self._check_past_period()
        self.title = self.compute_title()
        super().validate()

    def on_trash(self):
        # Deletion is not blocked by references (reference data); only past periods are protected.
        self._check_past_period(deleting=True)

    def _skip_checks(self):
        return bool(frappe.flags.in_install or frappe.flags.in_import)

    def _organization_title(self):
        return frappe.db.get_value("Organization", self.organization, "title") or self.organization

    def _check_organization_access(self):
        """An organization closed by User Permission is a platform PermissionError."""
        if not self.organization or self.flags.ignore_permissions or self._skip_checks():
            return
        if frappe.session.user == "Administrator" or not frappe.db.exists("Organization", self.organization):
            return
        # a name-only stub: loading the whole Organization is not needed for the User Permission check
        stub = frappe._dict(doctype="Organization", name=self.organization)
        if not frappe.has_permission("Organization", "read", doc=stub):
            frappe.throw(
                _("Not permitted to access Organization {0}").format(self.organization), frappe.PermissionError
            )

    def _check_required(self):
        self.person_name = (self.person_name or "").strip()
        self.position_name = (self.position_name or "").strip()
        for field, label in (
            ("organization", "Організація"),
            ("responsible_kind", "Вид відповідальної особи"),
            ("valid_from", "Діє з"),
            ("person_name", "ПІБ"),
            ("position_name", "Посада"),
        ):
            if not self.get(field):
                frappe.throw(_("Не заповнено поле „{0}“").format(label), frappe.MandatoryError)

    def _check_code(self):
        filters = {"code": self.code}
        if not self.is_new():
            filters["name"] = ["!=", self.name]
        if self.code and frappe.db.exists(self.doctype, filters):
            frappe.throw(_("Код „{0}“ уже використовується").format(self.code))

    def _check_valid_from(self):
        if getdate(self.valid_from) < getdate(MIN_VALID_FROM):
            frappe.throw(_("Дата не може бути раніше 01.01.2000"))

    def _check_person_name(self):
        if len(self.person_name.split()) < 2:
            frappe.throw(_("Вкажіть прізвище та ім'я"))

    def _check_unique(self):
        if self.deletion_mark:
            return
        filters = {
            "organization": self.organization,
            "responsible_kind": self.responsible_kind,
            "valid_from": self.valid_from,
            "deletion_mark": 0,
        }
        if not self.is_new():
            filters["name"] = ["!=", self.name]
        if frappe.db.exists(self.doctype, filters):
            frappe.throw(
                _("Для організації „{0}“ на {1} вже призначено „{2}“").format(
                    self._organization_title(),
                    formatdate(self.valid_from, "dd.mm.yyyy"),
                    enums.label("responsible_kind", self.responsible_kind),
                )
            )

    def _check_employee(self):
        if not self.employee:
            return
        employee = frappe.db.get_value("Employee", self.employee, ["organization", "title"], as_dict=True)
        if employee and employee.organization != self.organization:
            frappe.throw(
                _("Співробітник „{0}“ не належить організації „{1}“").format(
                    employee.title or self.employee, self._organization_title()
                )
            )

    def _check_vat_kind(self):
        if self.responsible_kind == "vat_authorized" and not is_enabled("use_vat_accounting"):
            frappe.throw(_("Вид „Уповноважена особа ПДВ“ недоступний: вимкнено облік ПДВ"))

    def _check_past_period(self, deleting=False):
        """A record with valid_from before today is changed or deleted only by Адміністратор and Керівник."""
        if self.is_new() or self.flags.ignore_permissions or self._skip_checks():
            return
        if frappe.session.user == "Administrator" or set(frappe.get_roles()) & PAST_PERIOD_ROLES:
            return
        stored = frappe.db.get_value(self.doctype, self.name, "valid_from")
        if stored and getdate(stored) < getdate(nowdate()):
            frappe.throw(_("Зміна записів минулих періодів доступна лише адміністратору і керівнику"), frappe.PermissionError)

    def compute_title(self):
        kind = enums.label("responsible_kind", self.responsible_kind) if self.responsible_kind else ""
        date = formatdate(self.valid_from, "dd.mm.yyyy") if self.valid_from else ""
        return f"{kind}: {self.person_name or ''} з {date}"[:200]

    def short_signature(self):
        return short_signature(self.person_name)

    def validate_higher_perm_levels(self):
        """A change of deletion_mark by a user without permlevel 1 write access is a permission error."""
        if (
            not self.flags.ignore_permissions
            and not frappe.flags.in_install
            and frappe.session.user != "Administrator"
            and 1 not in self.get_permlevel_access("write")
        ):
            current = int(self.get("deletion_mark") or 0)
            stored = 0 if self.is_new() else int(frappe.db.get_value(self.doctype, self.name, "deletion_mark") or 0)
            if current != stored:
                frappe.throw(_("Not permitted to change Deletion Mark"), frappe.PermissionError)
        super().validate_higher_perm_levels()
