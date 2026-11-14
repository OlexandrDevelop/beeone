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
