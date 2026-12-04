# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Resource Kind catalog (ROB-002)."""

import re

try:
    import frappe
    from frappe import _
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg

from beeone_app.core.catalog import HiveFirmCatalog

HEX_COLOR_REGEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
ALLOWED_RESOURCE_TYPES = ("employee", "equipment", "workplace", "room")


class ResourceKind(HiveFirmCatalog):
    """Catalog of enterprise resource kinds."""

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
        self.validate_mandatory()
        self.assign_code()
        self.validate_code()
        self.validate_color()
        self.validate_resource_type()
        self.validate_unique_title()

    def assign_code(self):
        if not self.code and frappe:
            existing = frappe.get_all(
                "Resource Kind",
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
                frappe.throw(msg, title=_("Resource Kind"))
            raise ValueError(msg)

        if not self.get("resource_type"):
            self.resource_type = "equipment"

    def validate_code(self):
        if self.code and len(self.code) > 9:
            msg = _("Код не може бути довшим за 9 символів")
            if frappe:
                frappe.throw(msg, title=_("Resource Kind"))
            raise ValueError(msg)

    def validate_color(self):
        if self.color:
            self.color = self.color.strip()
            if not HEX_COLOR_REGEX.match(self.color):
                msg = _("Колір має бути у форматі #RRGGBB")
                if frappe:
                    frappe.throw(msg, title=_("Resource Kind"))
                raise ValueError(msg)

    def validate_resource_type(self):
        if self.resource_type not in ALLOWED_RESOURCE_TYPES:
            msg = _("Неприпустимий тип ресурсу: {0}").format(self.resource_type)
            if frappe:
                frappe.throw(msg, title=_("Resource Kind"))
            raise ValueError(msg)

    def validate_unique_title(self):
        if not self.title or not frappe:
            return
        title = self.title.strip()
        existing = frappe.get_all(
            "Resource Kind",
            filters={
                "title": title,
                "name": ["!=", self.name or ""],
                "deletion_mark": 0,
            },
            fields=["name"],
            limit=1,
        )
        if existing and not self.deletion_mark:
            msg = _("Вид ресурсу «{0}» уже існує").format(title)
            frappe.throw(msg, frappe.ValidationError, title=_("Resource Kind"))
