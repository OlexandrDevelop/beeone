# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Counterparty Segment catalog."""

import frappe

from beeone_app.core.catalog import HiveFirmCatalog
from beeone_app.counterparties import segment_fields, usage

HEAD_ROLES = {"Адміністратор", "Керівник"}


class CounterpartySegment(HiveFirmCatalog):
    """Flat catalog of counterparty segments with conditions and members."""

    def before_validate(self):
        # The author is filled automatically at the first write.
        if self.is_new() and not self.author:
            self.author = frappe.session.user

    def validate(self):
        super().validate()
        self._check_name()
        self._check_kind()
        self._check_author_rights()
        self._check_conditions()
        self._check_members()

    def _check_name(self):
        name = (self.segment_name or "").strip()
        if not name:
            frappe.throw("Не заповнено поле „Найменування“")
        taken = frappe.db.sql(
            "SELECT name FROM `tabCounterparty Segment` WHERE LOWER(segment_name) = LOWER(%s) "
            "AND IFNULL(deletion_mark, 0) = 0 AND name != %s LIMIT 1",
            (name, self.name or ""),
        )
        if taken and not self.deletion_mark:
            frappe.throw(f"Сегмент „{name}“ уже існує")

    def _check_kind(self):
        if not self.segment_kind:
            frappe.throw("Не заповнено поле „Вид сегмента“")
        if self.segment_kind == "dynamic":
            if not self.combine_mode:
                frappe.throw("Не заповнено поле „Поєднання умов“")
            if not self.get("conditions"):
                frappe.throw("Вкажіть хоча б одну умову сегмента")

    def _check_author_rights(self):
        """A sales manager changes only own segments; the head and the administrator any (also the deletion mark)."""
        if self.is_new() or self.flags.ignore_permissions or frappe.session.user == "Administrator":
            return
        if HEAD_ROLES & set(frappe.get_roles()):
            return
        author = frappe.db.get_value(self.doctype, self.name, "author")
        if author and author != frappe.session.user:
            frappe.throw("Змінювати сегмент може лише його автор або керівник", frappe.PermissionError)

    def _check_members(self):
        """Only elements, without repeats; checked for a static segment (a dynamic one is filled by the refresh)."""
        seen = set()
        for row in self.get("members") or []:
            member = row.counterparty
            if not member:
                continue
            if frappe.db.get_value("Counterparty", member, "is_group"):
                frappe.throw(f"„{member}“ — група контрагентів (рядок {row.idx})")
            if member in seen:
                frappe.throw(f"Контрагент „{member}“ уже є в складі сегмента (рядок {row.idx})")
            seen.add(member)

    def on_trash(self):
        """A segment used in mailings or automatic discounts cannot be deleted."""
        used = usage.segment_usage(self.name, limit=1)
        if used:
            frappe.throw(
                f"Сегмент „{self.segment_name or self.name}“ використовується в „{used[0][0]}“ — видалення неможливе",
                frappe.LinkExistsError,
            )

    def _check_conditions(self):
        """Conditions are for a dynamic segment only (KNT-043); a static one loses them silently."""
        if self.segment_kind != "dynamic":
            self.set("conditions", [])
            return
        for row in self.get("conditions") or []:
            error = segment_fields.check_condition(row)
            if error:
                frappe.throw(error)
