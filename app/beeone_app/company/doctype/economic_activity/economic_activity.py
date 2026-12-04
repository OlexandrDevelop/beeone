# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Economic Activity (КВЕД) catalog."""

import frappe
from frappe import _
from frappe.query_builder import Order
from frappe.query_builder.utils import DocType
from frappe.utils.nestedset import rebuild_node

from beeone_app.core.catalog import HiveFirmCatalog


def rebuild_kved_tree():
    doctype = "Economic Activity"
    parent_field = "parent_kved"
    table = DocType(doctype)
    column = getattr(table, parent_field)
    roots = (
        frappe.qb.from_(table)
        .where((column == "") | (column.isnull()))
        .orderby(table.name, order=Order.asc)
        .select(table.name)
    ).run(pluck=True)

    right = 1
    for root in roots:
        right = rebuild_node(doctype, root, right, parent_field)


class EconomicActivity(HiveFirmCatalog):
    """Hierarchical catalog of economic activities (ДК 009:2010)."""

    nsm_parent_field = "parent_kved"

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
                    or self.get(field.fieldname) == previous.get(field.fieldname)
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

    def on_update(self):
        if hasattr(super(), "on_update"):
            super().on_update()
        rebuild_kved_tree()

    def on_trash(self):
        if hasattr(super(), "on_trash"):
            super().on_trash()
        rebuild_kved_tree()

    def _check_deletion_mark_permission(self):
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
