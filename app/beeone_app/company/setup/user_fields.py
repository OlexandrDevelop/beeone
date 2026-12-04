"""Idempotent, data-preserving platform User customization."""
import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from beeone_app.company.doctype.currency import _set_property

ROLES = ("Керівник", "Менеджер з продажу", "Закупівельник", "Комірник", "Касир", "Бухгалтер-обліковець", "Адміністратор")


def _ensure_link_fields():
    """KOM-157: Employee link and the computed (not stored) list of access groups."""
    create_custom_fields({"User": [
        dict(fieldname="employee", label="Співробітник", fieldtype="Link", options="Employee", insert_after="mobile_no"),
        dict(fieldname="access_groups_display", label="Групи доступу", fieldtype="Text", read_only=1, is_virtual=1, insert_after="employee"),
    ]})
    frappe.clear_cache(doctype="User")


def ensure_user_fields():
    field = frappe.get_meta("User").get_field("comment")
    if field and field.fieldtype != "Text":
        raise RuntimeError("User.comment must be Text; reconcile existing data explicitly")
    if not field:
        create_custom_fields({"User": [dict(fieldname="comment", label="Comment", fieldtype="Text", insert_after="mobile_no")]})
    for name, length in (("email", 140), ("first_name", 60), ("last_name", 60), ("middle_name", 60), ("full_name", 180), ("mobile_no", 20), ("language", 10)):
        _set_property("User", name, "length", length, "Int")
    # Link and Data share varchar storage: preserve existing language codes.
    _set_property("User", "language", "fieldtype", "Data", "Data")
    _set_property("User", "language", "options", "", "Data")
    _ensure_link_fields()
    _set_property("Has Role", "role", "reqd", 1, "Check")
    for name in ("first_name", "last_name"):
        _set_property("User", name, "reqd", 1, "Check")
    _set_property("User", "full_name", "read_only", 1, "Check")
    for name, label in (("email", "Електронна пошта (логін)"), ("enabled", "Активний"), ("language", "Мова інтерфейсу"), ("mobile_no", "Мобільний телефон")):
        _set_property("User", name, "label", label, "Data")
    for name, value in (("title_field", "full_name"), ("search_fields", "full_name,email,username")):
        _set_property("User", name, name, value, "Data", True)
    for field in frappe.get_meta("User").fields:
        if field.fieldtype not in frappe.model.no_value_fields:
            _set_property("User", field.fieldname, "permlevel", 0 if field.fieldname == "full_name" else 1, "Int")
    frappe.permissions.setup_custom_perms("User")
    for role in ROLES:
        for level in (0, 1):
            filters = dict(parent="User", role=role, permlevel=level, if_owner=0)
            name = frappe.db.get_value("Custom DocPerm", filters)
            admin = role == "Адміністратор"
            values = dict(read=int(level == 0 or admin), write=int(admin), create=int(admin), delete=int(admin), select=1)
            if name:
                doc = frappe.get_doc("Custom DocPerm", name)
                if any(doc.get(k) != v for k, v in values.items()):
                    doc.update(values)
                    doc.save(ignore_permissions=True)
            else:
                frappe.get_doc(dict(doctype="Custom DocPerm", parenttype="DocType", parentfield="permissions", **filters, **values)).insert(ignore_permissions=True)
    frappe.clear_cache(doctype="User")
