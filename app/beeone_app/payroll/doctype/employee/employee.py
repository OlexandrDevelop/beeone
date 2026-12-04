# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Employee catalog (ZAR-008).

Numbering and identity checks are ZAR-009 (employee_form.py has the form handlers), IBAN, user and deletion checks
are ZAR-010, current personnel fields to ZAR-011.
"""

import re

import frappe
from frappe import _
from frappe.model.naming import getseries

from beeone_app.core.catalog import HiveFirmCatalog

OWN_ONLY_ROLE = "Співробітник"
WIDE_ROLES = {"Кадровик", "Бухгалтер", "Керівник", "System Manager", "Administrator"}


def _own_card_only(user) -> bool:
    """True for users who have the employee role and no wider role."""
    user = user or frappe.session.user
    if user == "Administrator":
        return False
    roles = set(frappe.get_roles(user))
    return OWN_ONLY_ROLE in roles and not (roles & WIDE_ROLES)


def has_permission(doc, ptype=None, user=None, **kwargs):
    user = user or frappe.session.user
    if _own_card_only(user):
        return (doc.get("user") or None) == user
    return _department_allowed(doc, user)


def _department_allowed(doc, user) -> bool:
    """Department is maintained from personnel data, so the stored value counts, not the loaded copy."""
    from frappe.core.doctype.user_permission.user_permission import get_user_permissions

    allowed = {p.get("doc") for p in get_user_permissions(user).get("Business Unit", [])}
    if not allowed or not doc.get("name"):
        return True
    department = frappe.db.get_value("Employee", doc.get("name"), "department")
    return not department or department in allowed


def permission_query_conditions(user=None):
    user = user or frappe.session.user
    if _own_card_only(user):
        return f"`tabEmployee`.`user` = {frappe.db.escape(user)}"
    return _department_conditions(user)


def _department_conditions(user) -> str:
    """A department head sees the employees of the departments allowed to them (and cards without a department)."""
    if user == "Administrator":
        return ""
    from frappe.core.doctype.user_permission.user_permission import get_user_permissions

    allowed = sorted({p.get("doc") for p in get_user_permissions(user).get("Business Unit", [])})
    if not allowed:
        return ""
    values = ", ".join(frappe.db.escape(d) for d in allowed)
    return f"(`tabEmployee`.`department` is null or `tabEmployee`.`department` = '' or `tabEmployee`.`department` in ({values}))"


class Employee(HiveFirmCatalog):
    """Employment relation of an individual with an organization."""

    # Fields with a default in the docs that are still mandatory: an explicit empty value is an error.
    DEFAULTED_MANDATORY = ("employment_type", "payout_method")

    def __init__(self, *args, **kwargs):
        values = args[0] if args and isinstance(args[0], dict) else kwargs
        explicit_empty = [f for f in self.DEFAULTED_MANDATORY if f in values and not values[f]]
        super().__init__(*args, **kwargs)
        self._explicit_empty = explicit_empty

    def _set_defaults(self):
        # Frappe fills empty values with the field default; the docs require the value to be given.
        super()._set_defaults()
        for fieldname in getattr(self, "_explicit_empty", ()):
            self.set(fieldname, None)

    def autoname(self):
        self.name = getseries("EMPLOYEE", 9)

    def validate(self):
        super().validate()
        from beeone_app.payroll.insurance import validate_special_service

        validate_special_service(self)
        self._set_current_fields()
        self._check_identity()
        self._check_employment_type()
        self._check_number()
        self._check_payout()
        self._check_user()
        self._check_deletion_mark()
        self.title = f"{self._short_name()} ({self.employee_number})"

    def _stored(self, *fields):
        """Stored values of a saved card (None for a new one)."""
        if self.is_new() or not self.name:
            return None
        return frappe.db.get_value("Employee", self.name, list(fields), as_dict=True)

    def _check_identity(self):
        for fieldname, message in (
            ("individual", "Не заповнено фізичну особу"),
            ("organization", "Не заповнено організацію"),
        ):
            if not self.get(fieldname):
                frappe.throw(_(message))
        stored = self._stored("individual", "organization")
        if stored:
            if stored.individual != self.individual:
                frappe.throw(_("Фізичну особу змінювати не можна"))
            if stored.organization != self.organization:
                frappe.throw(_("Організацію змінювати не можна; оформіть нову картку"))
        else:
            marked, full_name = frappe.db.get_value("Individual", self.individual, ["deletion_mark", "full_name"]) or (0, None)
            if marked:
                frappe.throw(_("Фізична особа „{0}“ позначена на видалення").format(full_name or self.individual))
        if self.employment_type == "main" and frappe.db.exists(
            "Employee",
            {
                "individual": self.individual,
                "organization": self.organization,
                "employment_type": "main",
                "name": ("!=", self.name or ""),
            },
        ):
            frappe.throw(_("Основне місце роботи фізичної особи в організації вже оформлено"))

    def _check_employment_type(self):
        if not self.employment_type:
            frappe.throw(_("Не заповнено тип зайнятості"))
        stored = self._stored("employment_type", "state")
        if stored and stored.state != "not_hired" and stored.employment_type != self.employment_type:
            frappe.throw(_("Тип зайнятості після прийому змінюється кадровим переведенням"))

    def _check_number(self):
        from beeone_app.payroll.doctype.employee.employee_form import can_edit_number

        stored = self._stored("employee_number")
        if stored and self.employee_number != stored.employee_number and not can_edit_number():
            frappe.throw(_("Табельний номер можна змінювати лише з правом «Керування кадровими даними»"))
        if not self.employee_number:
            self.employee_number = self._next_number()
        elif frappe.db.exists(
            "Employee",
            {
                "organization": self.organization,
                "employee_number": self.employee_number,
                "name": ("!=", self.name or ""),
            },
        ):
            frappe.throw(_("Табельний номер {0} уже використано").format(self.employee_number))

    def _check_payout(self):
        if not self.payout_method:
            frappe.throw(_("Не заповнено спосіб виплати"))
        if self.payout_method != "card":
            self.iban = None
            return
        if not self.iban:
            frappe.throw(_("Не заповнено IBAN для виплати на картку"))
        self.iban = re.sub(r"\s+", "", self.iban).upper()
        if not re.fullmatch(r"UA\d{27}", self.iban):
            frappe.throw(_("Невірний формат IBAN"))
        if int("".join(str(int(c, 36)) for c in self.iban[4:] + self.iban[:4])) % 97 != 1:
            frappe.throw(_("Невірна контрольна сума IBAN"))

    def _check_user(self):
        if not self.user:
            return
        other = frappe.db.get_value(
            "Employee", {"user": self.user, "name": ("!=", self.name or "")}, "title"
        )
        if other:
            frappe.throw(_("Користувач „{0}“ уже зв'язаний із співробітником „{1}“").format(self.user, other))

    def _check_deletion_mark(self):
        from beeone_app.payroll.doctype.employee.employee_form import DELETION_RIGHT, has_right

        stored = self._stored("deletion_mark")
        if int(self.deletion_mark or 0) == int((stored.deletion_mark if stored else 0) or 0):
            return
        if not has_right(DELETION_RIGHT):
            frappe.throw(_("Недостатньо прав для позначки на видалення"), frappe.PermissionError)
        if self.deletion_mark and self.state == "working":
            frappe.throw(_("Співробітник працює; спочатку оформіть звільнення"))

    def on_trash(self):
        if self._has_references():
            frappe.throw(_("Співробітника „{0}“ не можна видалити: на нього є посилання").format(self.title))

    def _has_references(self) -> bool:
        from frappe.model.delete_doc import check_if_doc_is_linked

        try:
            check_if_doc_is_linked(self, method="Delete")
        except frappe.LinkExistsError:
            return True
        return False

    def _next_number(self) -> str:
        """Next number in the organization: 9 digits, starting from 000000001."""
        numbers = frappe.get_all(
            "Employee", filters={"organization": self.organization}, pluck="employee_number"
        )
        last = max((int(n) for n in numbers if n and n.isdigit()), default=0)
        return str(last + 1).zfill(9)

    def _set_current_fields(self):
        """Values of the current personnel fields from the form are ignored: they come from personnel data."""
        from beeone_app.payroll.employee_history import current_fields

        values = current_fields(self.name) if self.name and not self.is_new() else current_fields(None)
        for fieldname, value in values.items():
            self.set(fieldname, value)

    def _short_name(self) -> str:
        last, first, middle = frappe.db.get_value(
            "Individual", self.individual, ["last_name", "first_name", "middle_name"]
        ) or (self.individual, None, None)
        initials = " ".join(f"{p.strip()[0]}." for p in (first, middle) if p and p.strip())
        return " ".join(p for p in (last, initials) if p)

    def set(self, key, value, as_value=False):
        # frappe.copy_doc copies no_copy fields: it marks the copy with __islocal and then
        # clears the name. A card copied that way gets a new number (docs: «при копіюванні — новий»);
        # a plain insert never clears the name of a local document.
        super().set(key, value, as_value=as_value)
        if key == "name" and value is None and self.get("__islocal"):
            super().set("employee_number", None)
