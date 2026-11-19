# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Additional Attribute Kind (Види додаткових реквізитів) catalog (KOM-011)."""

import frappe
from frappe import _
from hivefirm.core.catalog import HiveFirmCatalog


def ensure_characteristic_chart():
    """Ensure Characteristic Chart record exists for Additional Attribute Kind."""
    if not getattr(frappe, "db", None):
        return
    try:
        if not frappe.db.exists("DocType", "Characteristic Chart"):
            return
        if not frappe.db.exists("DocType", "Additional Attribute Kind"):
            return
        if not frappe.db.exists("Characteristic Chart", "Additional Attribute Kind"):
            doc = frappe.get_doc(
                {
                    "doctype": "Characteristic Chart",
                    "chart_doctype": "Additional Attribute Kind",
                    "value_types_field": "value_types",
                    "predefined_field": "predefined",
                }
            )
            doc.insert(ignore_permissions=True)
            from frappe.beeone import characteristic_chart as cc

            cc.clear_cache()
    except Exception:
        pass


class AdditionalAttributeKind(HiveFirmCatalog):
    """Catalog of additional attribute kinds (Characteristic Chart)."""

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
                "Additional Attribute Kind",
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
        self._check_value_types()

    def _check_title(self):
        title = (self.title or "").strip()
        if not title:
            frappe.throw(_("Не заповнено поле „Найменування“"))
        duplicate = frappe.db.exists(
            self.doctype,
            {"title": title, "scope": self.scope, "name": ["!=", self.name or ""]},
        )
        if duplicate:
            frappe.throw(_("Додатковий реквізит „{0}“ уже існує").format(title))

    def _check_scope(self):
        from hivefirm.company.attributes import available_scopes, scope_label

        if not self.scope:
            frappe.throw(_("Не заповнено поле „Область застосування“"))
        before = self.get_doc_before_save() if not self.is_new() else None
        if before and before.scope == self.scope:
            return
        if self.scope not in available_scopes():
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
        if before.predefined or self.predefined:
            frappe.throw(_("Предвизначений елемент видаляти не можна"))
        from hivefirm.company.attributes import scope_label, usage_count, usage_scope

        if usage_count(self.name):
            frappe.throw(
                _("Вид використовується в об'єктах області „{0}“").format(
                    _(scope_label(usage_scope(self.name)))
                )
            )

    def _check_value_types(self):
        from hivefirm.company import attributes as attrs

        rows = self.get("value_types") or []
        if not rows:
            frappe.throw(_("Вкажіть тип значення"))
        seen = set()
        for row in rows:
            value_type = (row.get("value_type") or "").strip()
            if not value_type:
                frappe.throw(_("Вкажіть тип значення"))
            if value_type in seen:
                frappe.throw(_("Тип „{0}“ вказано двічі").format(value_type))
            seen.add(value_type)
            if value_type not in attrs.PRIMITIVE_TYPES and value_type != attrs.LIST_TYPE:
                if not frappe.db.exists("DocType", value_type):
                    frappe.throw(_("Не знайдено вид об'єкта „{0}“").format(value_type))
                if value_type not in attrs.selectable_doctypes():
                    frappe.throw(_("Тип „{0}“ не можна вибрати").format(value_type))
            precision = row.get("precision")
            if not attrs.precision_in_range(value_type, precision):
                frappe.throw(_("Точність поза допустимим діапазоном"))
        self._check_removed_types(seen)

    def _check_removed_types(self, current):
        if self.is_new():
            return
        before = self.get_doc_before_save()
        if not before:
            return
        removed = {r.get("value_type") for r in before.get("value_types") or []} - current
        if not removed:
            return
        from hivefirm.company.attributes import has_values

        if has_values(self.name):
            frappe.throw(_("Тип використовується в значеннях"))

    def on_trash(self):
        if self.predefined:
            frappe.throw(_("Предвизначений елемент видаляти не можна"))
        from hivefirm.company.attributes import usage_count

        count = usage_count(self.name)
        if count:
            frappe.throw(_("Вид використовується в {0} об'єктах").format(count))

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
