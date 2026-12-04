"""Currency DocType extension helpers for the company module."""

import frappe


class Currency:
    """Enforce field-level write permissions on Currency updates."""

    def validate_higher_perm_levels(self):
        if not self.name or not frappe.db.exists("Currency", self.name):
            return super().validate_higher_perm_levels()
        fieldnames = [
            field.fieldname
            for field in frappe.get_meta("Currency").fields
            if field.permlevel
        ]
        previous = frappe.db.get_value(
            "Currency", self.name, fieldnames, as_dict=True
        )
        roles = frappe.get_roles(frappe.session.user)
        for field in frappe.get_meta("Currency").fields:
            if (
                not field.permlevel
                or self.get(field.fieldname) == previous.get(field.fieldname)
            ):
                continue
            if frappe.session.user != "Administrator" and "Адміністратор" not in roles:
                raise PermissionError(
                    f"Not permitted to change Currency field {field.fieldname}"
                )
        return super().validate_higher_perm_levels()


def _set_property(doctype, fieldname, property_name, value, property_type, for_doctype=False):
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter

    filters = {
        "doc_type": doctype,
        "field_name": fieldname,
        "property": property_name,
        "doctype_or_field": "DocType" if for_doctype else "DocField",
    }
    setter_name = frappe.db.get_value("Property Setter", filters, "name")
    if setter_name:
        setter = frappe.get_doc("Property Setter", setter_name)
        if setter.value != str(value) or setter.property_type != property_type:
            setter.value = str(value)
            setter.property_type = property_type
            setter.save(ignore_permissions=True)
        return
    make_property_setter(
        doctype,
        fieldname,
        property_name,
        value,
        property_type,
        for_doctype=for_doctype,
    )


def _ensure_permissions():
    """Set Currency CRUD and field-level rights without touching other DocTypes."""
    frappe.permissions.setup_custom_perms("Currency")

    write_roles = {"Бухгалтер", "Керівник", "Адміністратор"}
    if not frappe.db.exists("Role", "Бухгалтер"):
        frappe.get_doc({"doctype": "Role", "role_name": "Бухгалтер"}).insert(
            ignore_permissions=True
        )
    roles = set(frappe.get_all("Role", pluck="name"))
    roles.update(write_roles)

    levels = {
        0: roles,
        1: roles,
        2: roles,
    }
    for permlevel, level_roles in levels.items():
        for role in level_roles:
            name = frappe.db.get_value(
                "Custom DocPerm",
                {"parent": "Currency", "role": role, "permlevel": permlevel, "if_owner": 0},
                "name",
            )
            can_write = role in write_roles and permlevel == 0
            can_create_words = role == "Бухгалтер" and permlevel == 1
            can_admin_field = role == "Адміністратор" and permlevel in (1, 2)
            values = {
                "read": 1,
                "create": int(can_write or can_create_words),
                "write": int(can_write or can_admin_field),
                "delete": int(role == "Адміністратор" and permlevel == 0),
                "print": 1,
                "email": 1,
                "report": 1,
                "share": 1,
            }
            if name:
                row = frappe.get_doc("Custom DocPerm", name)
                changed = False
                for fieldname, value in values.items():
                    if row.get(fieldname) != value:
                        row.set(fieldname, value)
                        changed = True
                if changed:
                    row.save(ignore_permissions=True)
            else:
                frappe.get_doc(
                    {
                        "doctype": "Custom DocPerm",
                        "parent": "Currency",
                        "parenttype": "DocType",
                        "parentfield": "permissions",
                        "role": role,
                        "permlevel": permlevel,
                        "if_owner": 0,
                        **values,
                    }
                ).insert(ignore_permissions=True)


def ensure_currency_metadata():
    """Align platform Currency labels and permissions with HiveFirm's catalog."""
    if not frappe.db or not frappe.db.exists("DocType", "Currency"):
        return

    if not frappe.get_meta("Currency").get_field("symbol"):
        from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

        create_custom_fields(
            {
                "Currency": [
                    {
                        "fieldname": "symbol",
                        "fieldtype": "Data",
                        "label": "Symbol",
                        "length": 5,
                        "insert_after": "currency_name",
                    }
                ]
            },
            update=True,
        )

    properties = (
        ("currency_name", "label", "Код (ISO 4217)", "Data", False),
        ("currency_name", "length", 3, "Int", False),
        ("title_field", "title_field", "title", "Data", True),
        ("show_title_field_in_link", "show_title_field_in_link", 1, "Check", True),
        ("search_fields", "search_fields", "currency_name,title,numeric_code", "Data", True),
    )
    for fieldname, prop, value, prop_type, for_doctype in properties:
        _set_property("Currency", fieldname, prop, value, prop_type, for_doctype)

    # The platform Currency DocType has a standard `symbol` field. Adjust its
    # existing DocField through Property Setters rather than creating a duplicate.
    if frappe.get_meta("Currency").get_field("symbol"):
        for prop, value, prop_type in (("label", "Symbol", "Data"), ("length", 5, "Int")):
            _set_property("Currency", "symbol", prop, value, prop_type)

    _ensure_permissions()
