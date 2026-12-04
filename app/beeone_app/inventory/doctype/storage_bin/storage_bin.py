# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Storage Bin catalog (SKL-002).

Hierarchical catalog of warehouse bins owned by a warehouse (docs/склад/комірки.md).
Field behaviour is SKL-003, choice restrictions and checks on save are SKL-004 (storage_bin_form.py).
"""

import frappe
from frappe import _
from frappe.utils import cint

from beeone_app.core.catalog import HiveFirmCatalog
from beeone_app.inventory.doctype.storage_bin import storage_bin_form as form


class StorageBin(HiveFirmCatalog):
    def autoname(self):
        self.assign_code()
        form.check_code_unique(self)
        self.name = self.code

    def before_insert(self):
        self.assign_code()

    def assign_code(self):
        if self.code:
            return
        top = frappe.db.sql(
            """select max(code) from "tabStorage Bin" where code ~ '^[0-9]+$'"""
        )[0][0]
        self.code = f"{int(top or 0) + 1:08d}"

    def validate(self):
        super().validate()
        form.validate_storage_bin(self)

    def on_update(self):
        form.enforce_single_default(self)
        form.cascade_deletion_mark(self)

    def validate_higher_perm_levels(self):
        """Frappe silently resets fields above permlevel 0; an attempt to change the mark is an error."""
        if not (self.flags.ignore_permissions or frappe.flags.in_install or frappe.session.user == "Administrator"):
            previous = 0 if self.is_new() else cint(frappe.db.get_value(self.doctype, self.name, "deletion_mark"))
            if cint(self.deletion_mark) != previous and 1 not in self.get_permlevel_access("write"):
                frappe.throw(
                    _("Позначити комірку на видалення може лише Керівник"), frappe.PermissionError
                )
        super().validate_higher_perm_levels()


def _span(value, name):
    try:
        start, end = (int(v) for v in value)
    except (TypeError, ValueError):
        frappe.throw(_("Діапазон „{0}“ має бути парою (від, до)").format(name))
    if start > end:
        frappe.throw(_("Діапазон „{0}“: початок більший за кінець").format(name))
    return range(start, end + 1)


@frappe.whitelist()
def bulk_create_bins(warehouse, rack_prefix, racks, rows, shelves, parent=None):
    """Command «Створити комірки пакетом»: template «стелаж-ряд-полиця» (docs/склад/комірки.md, «Форми»).

    Rack is a group 'Стелаж <prefix><i>', element is '<prefix><i>-<row>-<shelf>'; ranges are inclusive.
    Existing bins (by title in the warehouse) are skipped. Returns the number of bins created.
    """
    frappe.has_permission("Storage Bin", "create", throw=True)
    racks, rows, shelves = (frappe.parse_json(v) if isinstance(v, str) else v for v in (racks, rows, shelves))
    rack_range, row_range, shelf_range = _span(racks, "racks"), _span(rows, "rows"), _span(shelves, "shelves")
    rack_prefix = rack_prefix or ""
    parent = parent or None
    has_default = bool(frappe.db.exists("Storage Bin", {"warehouse": warehouse, "is_default": 1}))
    created = 0

    def ensure(title, is_group, parent_bin):
        nonlocal created, has_default
        existing = frappe.db.get_value(
            "Storage Bin", {"warehouse": warehouse, "title": title, "deletion_mark": 0}, "name"
        )
        if existing:
            return existing
        make_default = not is_group and not has_default
        doc = frappe.get_doc(
            {
                "doctype": "Storage Bin",
                "title": title,
                "warehouse": warehouse,
                "parent_bin": parent_bin,
                "is_group": 1 if is_group else 0,
                "is_default": 1 if make_default else 0,
            }
        ).insert()
        has_default = has_default or make_default
        created += 1
        return doc.name

    for i in rack_range:
        rack = ensure(f"Стелаж {rack_prefix}{i}", True, parent)
        for row in row_range:
            for shelf in shelf_range:
                ensure(f"{rack_prefix}{i}-{row}-{shelf}", False, rack)
    return created
