# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Business Line catalog."""

try:
    import frappe
    from frappe import _
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg

from beeone_app.core.catalog import HiveFirmCatalog


class BusinessLine(HiveFirmCatalog):
    """Business Line — a flat finance catalog."""

    def autoname(self):
        self.name = frappe.model.naming.make_autoname("NL-.#####")
        self.code = self.name[:9]

    def validate(self):
        self._check_predefined_mark()
        super().validate()
        self._check_title()
        self._check_overhead_flag()

    def on_trash(self):
        if hasattr(super(), "on_trash"):
            super().on_trash()
        if self.get("predefined_id"):
            frappe.throw(_("Предвизначений напрям видаляти не можна"), title=_("Predefined Element"))
        if self._is_referenced():
            frappe.throw(_("Напрям використовується, видалити не можна"), title=_("Business Line"))

    def _check_predefined_mark(self):
        if self.get("deletion_mark") and self._predefined_id():
            frappe.throw(_("Предвизначений напрям видаляти не можна"), title=_("Predefined Element"))

    def _predefined_id(self):
        if self.get("predefined_id"):
            return self.predefined_id
        if not self.is_new():
            return frappe.db.get_value(self.doctype, self.name, "predefined_id")
        return None

    def _check_title(self):
        title = (self.get("title") or "").strip()
        if not title:
            frappe.throw(_("Title is required"), title=_("Mandatory Field"))
        self.title = title
        duplicate = frappe.db.sql(
            "select name from `tabBusiness Line` where lower(title) = lower(%s) and name != %s limit 1",
            (title, self.name or ""),
        )
        if duplicate:
            frappe.throw(_("Напрям діяльності „{0}“ вже існує").format(title), title=_("Duplicate"))

    def _check_overhead_flag(self):
        if self.is_new():
            return
        old = frappe.db.get_value(self.doctype, self.name, ["is_overhead", "predefined_id"], as_dict=True)
        if not old or int(old.is_overhead or 0) == int(self.get("is_overhead") or 0):
            return
        if old.predefined_id:
            self.is_overhead = old.is_overhead
            return
        if self._has_movements():
            frappe.throw(_("Напрям використовується; змінити ознаку не можна"), title=_("Business Line"))

    def _has_movements(self):
        return any(
            frappe.db.exists(register, {"business_line": self.name})
            for register in ("Income Expense", "Income Expense Cash Basis", "Financial Result")
        )

    def _is_referenced(self):
        """True when a register or any document/table links to this line."""
        if self._has_movements():
            return True
        links = frappe.get_all(
            "DocField", filters={"fieldtype": "Link", "options": self.doctype}, fields=["parent", "fieldname"]
        )
        links += frappe.get_all(
            "Custom Field", filters={"fieldtype": "Link", "options": self.doctype}, fields=["dt as parent", "fieldname"]
        )
        for link in links:
            if link.parent == self.doctype or not frappe.db.table_exists(link.parent):
                continue
            if frappe.db.exists(link.parent, {link.fieldname: self.name}):
                return True
        return False
