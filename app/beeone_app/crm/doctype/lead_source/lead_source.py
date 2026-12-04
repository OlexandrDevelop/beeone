# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for DocType Lead Source (CRM-003)."""

try:
    import frappe
    from frappe import _
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg

from beeone_app.core.catalog import HiveFirmCatalog


class LeadSource(HiveFirmCatalog):
    """DocType Lead Source — джерела залучення лідів."""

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
        self.validate_monthly_cost()
        self.validate_unique_title()

    def assign_code(self):
        if not self.code and frappe:
            existing = frappe.get_all(
                "Lead Source",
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
            msg = _("Не заповнено поле „Найменування“")
            if frappe:
                frappe.throw(msg, title=_("Lead Source"))
            raise ValueError(msg)

    def validate_code(self):
        if self.code and len(self.code) > 9:
            msg = _("Код не може бути довшим за 9 символів")
            if frappe:
                frappe.throw(msg, title=_("Lead Source"))
            raise ValueError(msg)

    def validate_monthly_cost(self):
        if self.monthly_cost is not None and float(self.monthly_cost) < 0:
            msg = _("Витрати не можуть бути від'ємними")
            if frappe:
                frappe.throw(msg, title=_("Lead Source"))
            raise ValueError(msg)

    def validate_unique_title(self):
        if not self.title or not frappe:
            return
        title = self.title.strip()
        existing = frappe.get_all(
            "Lead Source",
            filters={
                "title": title,
                "name": ["!=", self.name or ""],
                "deletion_mark": 0,
            },
            fields=["name"],
            limit=1,
        )
        if existing and not self.deletion_mark:
            msg = _("Джерело «{0}» уже існує").format(title)
            frappe.throw(msg, frappe.ValidationError, title=_("Lead Source"))

    def on_trash(self):
        if hasattr(super(), "on_trash"):
            super().on_trash()
        if not frappe:
            return
        # Check usage in Lead or Counterparty
        used_in_lead = frappe.db.exists("Lead", {"source": self.name}) if frappe.db.table_exists("Lead") else False
        used_in_counterparty = (
            frappe.db.exists("Counterparty", {"lead_source": self.name})
            if frappe.db.table_exists("Counterparty")
            else False
        )
        if used_in_lead or used_in_counterparty:
            msg = _("Джерело «{0}» використовується").format(self.title)
            frappe.throw(msg, frappe.ValidationError, title=_("Lead Source"))
