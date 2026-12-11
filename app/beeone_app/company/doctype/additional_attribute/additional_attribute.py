# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Additional Attribute (Додаткові реквізити і відомості, набори) catalog (KOM-012)."""

import frappe
from frappe import _
from beeone_app.core.catalog import BeeOneCatalog


class AdditionalAttribute(BeeOneCatalog):
    """Set of additional attributes with its own attribute table."""

    def autoname(self):
        if not self.code:
            self.assign_code()
        elif frappe.db.exists(self.doctype, self.code):
            frappe.throw(_("Код „{0}“ уже використовується").format(self.code))
        self.name = self.code

    def before_insert(self):
        if not self.code:
            self.assign_code()
        if not self.name:
            self.name = self.code

    def assign_code(self):
        if not self.code and frappe and getattr(frappe, "db", None):
            existing = frappe.get_all(
                "Additional Attribute",
                filters={"code": ["is", "set"]},
                fields=["code"],
                order_by="code desc",
                limit_page_length=50,
            )
            max_num = 0
            for row in existing:
                c = row.get("code")
                if c and str(c).isdigit():
                    num = int(c)
                    if num > max_num:
                        max_num = num
            self.code = f"{max_num + 1:09d}"
        elif not self.code:
            self.code = "000000001"

    def validate_higher_perm_levels(self):
        if not self.name or not frappe.db.exists(self.doctype, self.name):
            return super().validate_higher_perm_levels()

        fieldnames = [
            field.fieldname
            for field in frappe.get_meta(self.doctype).fields
            if field.permlevel
        ]
        if fieldnames:
            previous = frappe.db.get_value(
                self.doctype, self.name, fieldnames, as_dict=True
            )
            roles = frappe.get_roles(frappe.session.user)
            for field in frappe.get_meta(self.doctype).fields:
                if (
                    not field.permlevel
                    or self.get(field.fieldname) == (previous.get(field.fieldname) if previous else None)
                ):
                    continue
                if frappe.session.user != "Administrator" and "Адміністратор" not in roles:
                    raise frappe.PermissionError(
                        f"Not permitted to change {self.doctype} field {field.fieldname}"
                    )

        return super().validate_higher_perm_levels()

    def validate(self):
        super().validate()
        self._check_deletion_mark_permission()
        self._check_title()
        self._check_scope()
        self._check_code()
        self._check_scope_change()
        self._check_predefined_disabled()
        self._check_attribute_rows()

    def _check_title(self):
        title = (self.title or "").strip()
        if not title:
            frappe.throw(_("Не заповнено поле „Найменування“"))
        if frappe.db.exists(
            self.doctype,
            {"title": title, "scope": self.scope, "name": ["!=", self.name or ""]},
        ):
            frappe.throw(_("Набір „{0}“ уже існує").format(title))

    def _check_scope(self):
        from beeone_app.company.attributes import scope_available, scope_label

        if not self.scope:
            frappe.throw(_("Не заповнено поле „Область застосування“"))
        before = self.get_doc_before_save() if not self.is_new() else None
        if before and before.scope == self.scope:
            return
        if not scope_available(self.scope):
            frappe.throw(
                _("Область „{0}“ недоступна: вимкнено відповідну опцію").format(
                    _(scope_label(self.scope))
                )
            )

    def _check_code(self):
        if self.code and frappe.db.exists(
            self.doctype, {"code": self.code, "name": ["!=", self.name or ""]}
        ):
            frappe.throw(_("Код „{0}“ уже використовується").format(self.code))

    def _check_scope_change(self):
        if self.is_new():
            return
        before = self.get_doc_before_save()
        if not before or before.scope == self.scope:
            return
        from beeone_app.company.doctype.additional_attribute.additional_attribute_form import (
            set_in_use,
        )

        if set_in_use(self.name):
            frappe.throw(_("Область набору, що діє, змінювати не можна"))

    def _check_predefined_disabled(self):
        if self.predefined and self.disabled:
            frappe.throw(_("Предвизначений елемент видаляти не можна"))

    def _check_attribute_rows(self):
        seen = set()
        for row in self.get("attributes") or []:
            kind = row.attribute_kind
            if not kind:
                frappe.throw(_("Не заповнено поле „Вид реквізиту“"))
            label = frappe.db.get_value("Additional Attribute Kind", kind, ["title", "scope"], as_dict=True)
            title = (label or {}).get("title") or kind
            if label and label.scope != self.scope:
                frappe.throw(_("Вид „{0}“ належить іншій області").format(title))
            if kind in seen:
                frappe.throw(_("Вид „{0}“ уже є в наборі").format(title))
            seen.add(kind)
        for index, row in enumerate(self.get("attributes") or [], start=1):
            row.idx = index

    def on_trash(self):
        if self.predefined:
            frappe.throw(_("Предвизначений елемент видаляти не можна"))

    def _check_deletion_mark_permission(self):
        if not frappe or not getattr(frappe, "db", None):
            return
        if self.is_new():
            changed = bool(self.deletion_mark)
        else:
            old_value = frappe.db.get_value(self.doctype, self.name, "deletion_mark")
            changed = bool(self.deletion_mark) != bool(old_value)

        if changed and "Адміністратор" not in frappe.get_roles(frappe.session.user):
            frappe.throw(
                _("Only Адміністратор can change the deletion mark"),
                frappe.PermissionError,
            )


LIST_COLUMNS = [
    {"fieldname": "title", "label": "Найменування"},
    {"fieldname": "scope", "label": "Область застосування"},
    {"fieldname": "attributes_count", "label": "Кількість реквізитів", "computed": 1},
]


@frappe.whitelist()
def get_list_columns():
    """List columns; `attributes_count` is computed on the server (rows of the table), not stored."""
    return [dict(column) for column in LIST_COLUMNS]


@frappe.whitelist()
def get_attributes_counts(names=None):
    """Number of table rows per set: {name: count}; sets without rows give 0."""
    names = frappe.parse_json(names) if isinstance(names, str) else names
    filters = {"parenttype": "Additional Attribute", "parentfield": "attributes"}
    if names:
        filters["parent"] = ["in", names]
    rows = frappe.get_all(
        "Additional Attribute Item",
        filters=filters,
        fields=["parent", {"COUNT": "name", "as": "cnt"}],
        group_by="parent",
        limit_page_length=0,
    )
    counts = {name: 0 for name in names or []}
    counts.update({row.parent: row.cnt for row in rows})
    return counts


@frappe.whitelist()
def pick_kinds(set_name, kinds):
    """Add table rows for the kinds that are not in the set yet; returns the number added."""
    kinds = frappe.parse_json(kinds) if isinstance(kinds, str) else kinds
    doc = frappe.get_doc("Additional Attribute", set_name)
    doc.check_permission("write")
    present = {row.attribute_kind for row in doc.get("attributes") or []}
    added = 0
    for kind in kinds or []:
        if not kind or kind in present:
            continue
        info = frappe.db.get_value(
            "Additional Attribute Kind", kind, ["title", "scope", "required"], as_dict=True
        )
        if not info:
            frappe.throw(_("Вид „{0}“ недоступний для вибору").format(kind))
        if info.scope != doc.scope:
            frappe.throw(_("Вид „{0}“ належить іншій області").format(info.title or kind))
        doc.append(
            "attributes",
            {"attribute_kind": kind, "required_in_set": 1 if info.required else 0},
        )
        present.add(kind)
        added += 1
    if added:
        doc.save()
    return added
