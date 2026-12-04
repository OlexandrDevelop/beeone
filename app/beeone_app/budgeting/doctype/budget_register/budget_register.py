# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Budget Register: turnover register of approved budget figures (BUD-007).

Single source of truth: docs/бюджетування/регістр-бюджети.md. Rows are written only by the Budget registrar.
"""

import frappe
from frappe import _
from frappe.model.document import Document

from beeone_app.budgeting.enums import BUDGET_DIRECTION, BUDGET_KIND
from beeone_app.budgeting.overlap import check_overlap  # noqa: F401  (called by Budget.make_movements before the write)

REGISTER = "Budget Register"
WRITE_RIGHTS = {"write", "create", "delete", "submit", "cancel", "amend"}
ITEM_TYPES = ("Income Expense Item", "Cash Flow Item", "Management Account")
INDEXES = {
    "budget_register_period": ["organization", "scenario", "budget_kind", "plan_period"],
    "budget_register_item": ["item"],
}


def ensure_register():
    """Ensure the platform Register document and the indexes exist and are up to date."""
    if not hasattr(frappe, "db") or not frappe.db:
        return
    if not frappe.db.exists("DocType", "Register"):
        return

    def field(fieldname, role, restrict=0):
        return {"doctype": "Register Field", "fieldname": fieldname, "role": role, "restrict_rows": restrict}

    values = {
        "register_kind": "Accumulation: Turnover",
        "registrar_type_field": "registrar_type",
        "registrar_field": "registrar",
        "line_no_field": "line_no",
        "date_field": "posting_date",
        "time_field": "posting_time",
        "direction_field": "movement",
        "totals": "Monthly turnovers",
    }
    fields = [field("organization", "Dimension", 1)]
    fields += [
        field(name, "Dimension")
        for name in ("scenario", "budget_kind", "plan_period", "direction", "department", "business_line", "item")
    ]
    fields.append(field("amount", "Resource"))

    if frappe.db.exists("Register", REGISTER):
        reg = frappe.get_doc("Register", REGISTER)
    else:
        reg = frappe.get_doc({"doctype": "Register", "register_doctype": REGISTER})
    reg.update(values)
    reg.set("fields", fields)
    # negative amounts are not controlled (docs: «Контроль»)
    reg.set("control_negative", [])
    reg.flags.ignore_validate = True
    reg.save(ignore_permissions=True)

    try:
        from frappe.beeone import db
        from frappe.beeone.registers.indexes import ensure_register_indexes

        ensure_register_indexes(reg)
        table = "tab" + REGISTER
        if db.table_exists(table):
            for tag, columns in INDEXES.items():
                db.ensure_columns_index(table, tag, columns)
    except Exception:
        frappe.log_error(f"{REGISTER}: indexes were not created")
    try:
        from frappe.beeone.registers.meta import clear_cache

        clear_cache()
    except Exception:
        pass


def on_doctype_update():
    ensure_register()


after_doctype_insert = on_doctype_update


def has_permission(doc, ptype=None, user=None, **kwargs):
    """Nobody changes the register by hand; rows are limited by the allowed organizations."""
    if ptype in WRITE_RIGHTS:
        return False
    from frappe.beeone.registers.rights import has_row_access

    return has_row_access(doc, user, REGISTER)


def permission_query_conditions(user=None):
    from frappe.beeone.registers.rights import query_conditions

    return query_conditions(REGISTER, user)


class BudgetRegister(Document):
    def validate(self):
        if self.get("item_type") and self.item_type not in ITEM_TYPES:
            frappe.throw(_("Недопустимий тип статті „{0}“").format(self.item_type))
        if self.get("budget_kind") and self.budget_kind not in BUDGET_KIND:
            frappe.throw(_("Недопустимий вид бюджету „{0}“").format(self.budget_kind))
        if self.get("direction") and self.direction not in BUDGET_DIRECTION:
            frappe.throw(_("Недопустимий напрям показника „{0}“").format(self.direction))

    def before_insert(self):
        # the register is written by posting (record sets), which does not go through the document insert
        frappe.throw(_("Регістр „Бюджети“ змінюють лише документи проведення"), frappe.PermissionError)
