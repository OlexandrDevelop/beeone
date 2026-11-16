# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Consignment Stock: stock transferred to / accepted on commission (SKL-010). Rows are written only by posting documents."""

import frappe
from frappe import _
from frappe.model.document import Document

REGISTER = "Consignment Stock"
GROUP_DOCTYPE = "Counterparty Access Group"
WRITE_RIGHTS = {"write", "create", "delete", "submit", "cancel", "amend"}


def ensure_register():
    """Ensure the platform Register document exists and is up to date for Consignment Stock."""
    if not hasattr(frappe, "db") or not frappe.db:
        return
    if not frappe.db.exists("DocType", "Register"):
        return

    def dimension(fieldname, restrict=0):
        return {"doctype": "Register Field", "fieldname": fieldname, "role": "Dimension", "restrict_rows": restrict}

    values = {
        "register_kind": "Accumulation: Balance",
        "registrar_type_field": "registrar_type",
        "registrar_field": "registrar",
        "line_no_field": "line_no",
        "date_field": "posting_date",
        "time_field": "posting_time",
        "direction_field": "direction",
        "totals": "Monthly turnovers + current balance",
    }
    fields = [
        dimension("organization", 1),
        dimension("kind"),
        dimension("state"),
        dimension("counterparty", 1),
        dimension("contract"),
        dimension("item"),
        dimension("item_variant"),
        dimension("batch"),
        {"doctype": "Register Field", "fieldname": "qty", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "amount", "role": "Resource"},
    ]
    control = [{"doctype": "Register Control Field", "fieldname": "qty"}]

    if frappe.db.exists("Register", REGISTER):
        reg = frappe.get_doc("Register", REGISTER)
    else:
        reg = frappe.get_doc({"doctype": "Register", "register_doctype": REGISTER})
    reg.update(values)
    reg.set("fields", fields)
    reg.set("control_negative", control)
    reg.flags.ignore_validate = True
    reg.save(ignore_permissions=True)

    try:
        from frappe.beeone import db
        from frappe.beeone.registers.indexes import ensure_register_indexes

        ensure_register_indexes(reg)
        table = "tab" + REGISTER
        if db.table_exists(table):
            db.ensure_columns_index(table, "kind_counterparty_contract", ["kind", "counterparty", "contract"])
            db.ensure_columns_index(table, "item", ["item"])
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


def _allowed_groups(user=None):
    """Counterparty Access Groups the user is limited to; None means no limit."""
    from frappe.beeone.registers.rights import is_unrestricted

    user = user or frappe.session.user
    if is_unrestricted(user):
        return None
    permissions = frappe.permissions.get_user_permissions(user) or {}
    groups = [p.get("doc") for p in permissions.get(GROUP_DOCTYPE) or []]
    return groups or None


def has_permission(doc, ptype=None, user=None, **kwargs):
    """Nobody changes the register by hand; rows are limited by organizations, counterparties and their access groups."""
    if ptype in WRITE_RIGHTS:
        return False
    from frappe.beeone.registers.rights import has_row_access

    if not has_row_access(doc, user, REGISTER):
        return False
    groups = _allowed_groups(user)
    if groups and doc:
        if isinstance(doc, str):
            doc = frappe.get_lazy_doc(REGISTER, doc)
        counterparty = doc.get("counterparty")
        if counterparty and frappe.db.get_value("Counterparty", counterparty, "access_group") not in groups:
            return False
    return True


def permission_query_conditions(user=None):
    from frappe.beeone.registers.rights import query_conditions

    conditions = [query_conditions(REGISTER, user)]
    groups = _allowed_groups(user)
    if groups:
        values = ", ".join(frappe.db.escape(g, percent=False) for g in groups)
        conditions.append(
            f"(`tab{REGISTER}`.`counterparty` in "
            f"(select `name` from `tabCounterparty` where `access_group` in ({values})))"
        )
    return " and ".join(c for c in conditions if c)


class ConsignmentStock(Document):
    def before_insert(self):
        # the register is written by posting (record sets), which does not go through the document insert
        frappe.throw(_("Регістр „Запаси на комісії“ змінюють лише документи проведення"), frappe.PermissionError)
