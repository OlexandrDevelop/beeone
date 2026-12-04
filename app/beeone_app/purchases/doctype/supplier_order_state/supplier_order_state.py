# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for DocType Supplier Order State (ZAK-002)."""

import re

try:
    import frappe
    from frappe import _
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg

from beeone_app.core.catalog import HiveFirmCatalog

HEX_COLOR_REGEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
ALLOWED_STATE_GROUPS = ("open", "in_progress", "completed", "canceled")


class SupplierOrderState(HiveFirmCatalog):
    """Catalog of supplier order states."""

    def autoname(self):
        if not self.code:
            self.assign_code()
        if not self.name:
            self.name = self.code

    def before_insert(self):
        self.assign_code()
        if not self.name:
            self.name = self.code

    def validate(self):
        super().validate()
        self.assign_code()
        self.validate_mandatory()
        self.validate_code()
        self.validate_state_group()
        self.validate_color()
        self.validate_sort_order()
        self.validate_unique_title()
        self.validate_predefined_protection()

    def assign_code(self):
        if not self.code and frappe:
            existing = frappe.get_all(
                "Supplier Order State",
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

    def validate_mandatory(self):
        if not self.get("title") or not str(self.get("title")).strip():
            msg = _("Не заповнено найменування")
            if frappe:
                frappe.throw(msg, title=_("Supplier Order State"))
            raise ValueError(msg)

        if not self.get("state_group"):
            # Support legacy state_type if present
            if self.get("state_type"):
                val = self.get("state_type")
                self.state_group = "canceled" if val == "cancelled" else val
            else:
                self.state_group = "open"

    def validate_code(self):
        if self.code and len(self.code) > 9:
            msg = _("Код не може бути довшим за 9 символів")
            if frappe:
                frappe.throw(msg, title=_("Supplier Order State"))
            raise ValueError(msg)

    def validate_state_group(self):
        if self.state_group not in ALLOWED_STATE_GROUPS:
            msg = _("Неприпустима група стану: {0}").format(self.state_group)
            if frappe:
                frappe.throw(msg, title=_("Supplier Order State"))
            raise ValueError(msg)

        if not self.is_new() and frappe:
            old_group = frappe.db.get_value(self.doctype, self.name, "state_group")
            if old_group and old_group != self.state_group:
                if self.predefined_id:
                    msg = _("Групу предвизначеного стану не можна змінювати")
                    frappe.throw(msg, title=_("Supplier Order State"))

                if frappe.db.table_exists("Supplier Order"):
                    doc_count = frappe.db.count("Supplier Order", {"order_state": self.name})
                    if doc_count > 0:
                        msg = _("Стан «{0}» використовується у {1} документах — групу змінити неможливо").format(
                            self.title, doc_count
                        )
                        frappe.throw(msg, title=_("Supplier Order State"))

    def validate_color(self):
        if self.color:
            self.color = self.color.strip()
            if not HEX_COLOR_REGEX.match(self.color):
                msg = _("Некоректний колір")
                if frappe:
                    frappe.throw(msg, title=_("Supplier Order State"))
                raise ValueError(msg)

    def validate_sort_order(self):
        if self.sort_order is None and frappe:
            existing = frappe.get_all(
                "Supplier Order State",
                fields=["sort_order"],
                order_by="sort_order desc",
                limit_page_length=1,
            )
            max_sort = existing[0].get("sort_order") if existing and existing[0].get("sort_order") is not None else 0
            self.sort_order = max_sort + 10
        elif self.sort_order is not None and int(self.sort_order) < 0:
            msg = _("Порядок має бути >= 0")
            if frappe:
                frappe.throw(msg, title=_("Supplier Order State"))
            raise ValueError(msg)

    def validate_unique_title(self):
        if not self.title or not frappe:
            return
        title = self.title.strip()
        existing = frappe.get_all(
            "Supplier Order State",
            filters={
                "title": title,
                "name": ["!=", self.name or ""],
                "deletion_mark": 0,
            },
            fields=["name"],
            limit=1,
        )
        if existing and not self.deletion_mark:
            msg = _("Стан «{0}» уже існує").format(title)
            frappe.throw(msg, frappe.ValidationError, title=_("Supplier Order State"))

    def validate_predefined_protection(self):
        if not frappe or not self.predefined_id:
            return
        if self.deletion_mark:
            msg = _("Предвизначений стан не можна позначити на видалення")
            frappe.throw(msg, frappe.ValidationError, title=_("Supplier Order State"))

    def on_trash(self):
        if hasattr(super(), "on_trash"):
            super().on_trash()
        if self.predefined_id and frappe:
            msg = _("Предвизначений стан не можна видалити")
            frappe.throw(msg, frappe.ValidationError, title=_("Supplier Order State"))
