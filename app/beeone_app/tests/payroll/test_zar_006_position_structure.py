"""Structural coverage for the Position catalog (ZAR-006)."""

import frappe
from beeone_app.tests.base import desk_names
from frappe.tests.utils import FrappeTestCase


DOCTYPE = "Position"


def _meta():
    return frappe.get_meta(DOCTYPE)


class TestPositionStructure(FrappeTestCase):
    def test_doctype_fields(self):
        fields = {field.fieldname: field for field in _meta().fields}
        expected = {
            "code": ("Data", 9),
            "title": ("Data", 100),
            "title_genitive": ("Data", 100),
            "kp_code": ("Data", 8),
            "comment": ("Text", None),
            "deletion_mark": ("Check", None),
        }
        for fieldname, (fieldtype, length) in expected.items():
            self.assertIn(fieldname, fields)
            self.assertEqual(fields[fieldname].fieldtype, fieldtype)
            if length is not None:
                self.assertEqual(fields[fieldname].length, length)
        self.assertTrue(fields["code"].read_only)

    def test_title_required_only(self):
        fields = {field.fieldname: field for field in _meta().fields}
        self.assertTrue(fields["title"].reqd)
        # code is also required by the reference docs, but it is generated automatically.
        self.assertFalse(any(field.reqd for name, field in fields.items() if name not in {"title", "code"}))

    def test_title_field(self):
        meta = _meta()
        self.assertEqual(meta.title_field, "title")
        self.assertIn("code", meta.search_fields)

    def test_no_child_tables_no_hierarchy(self):
        meta = _meta()
        self.assertFalse(meta.istable)
        self.assertFalse(meta.is_tree)
        self.assertFalse(any(field.fieldtype == "Table" for field in meta.fields))

    def test_permissions(self):
        permissions = _meta().permissions
        self.assertTrue(any(permission.role == "All" and permission.read for permission in permissions))
        for role in ("Кадровик", "Бухгалтер"):
            role_permission = next(permission for permission in permissions if permission.role == role)
            self.assertTrue(role_permission.create)
            self.assertTrue(role_permission.write)

        # Guest has no application role, so the All grant should permit reads only.
        self.assertTrue(frappe.has_permission(DOCTYPE, "read", user="Guest"))
        self.assertFalse(frappe.has_permission(DOCTYPE, "create", user="Guest"))
        self.assertFalse(frappe.has_permission(DOCTYPE, "write", user="Guest"))

    def test_factory_make_position(self):
        from beeone_app.tests.factories.payroll import make_position

        position = make_position()
        self.assertTrue(position.name)
        self.assertTrue(position.title)
        self.assertTrue(position.code)
        self.assertTrue(frappe.db.exists(DOCTYPE, position.name))

    def test_in_desk(self):
        from beeone_app.payroll.platform import DESK

        self.assertIn("Position", desk_names(DESK["payroll"]))

    def test_list_view_fields(self):
        fields = {field.fieldname: field for field in _meta().fields}
        self.assertTrue(fields["code"].in_list_view)
        self.assertTrue(fields["title"].in_list_view)
        self.assertTrue(fields["kp_code"].in_list_view)
