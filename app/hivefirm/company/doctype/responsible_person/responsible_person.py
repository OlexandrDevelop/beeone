# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Responsible Person (Відповідальні особи організацій) catalog (KOM-014)."""

import frappe
from frappe import _
from frappe.utils import formatdate
from hivefirm.company import enums
from hivefirm.company.utils import next_code
from hivefirm.core.catalog import HiveFirmCatalog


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
        self.title = self.compute_title()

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
