# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import frappe

from beeone_app.tests.base import HiveFirmTestCase


class TestResourceKindStructure(HiveFirmTestCase):
    def test_resource_kind_fields(self):
        meta = frappe.get_meta("Resource Kind")

        self.assertEqual(meta.module, "Services")
        self.assertEqual(meta.title_field, "title")

        code = meta.get_field("code")
        self.assertEqual(code.fieldtype, "Data")
        self.assertEqual(code.length, 9)
        self.assertTrue(code.read_only)
        self.assertTrue(code.unique)

        title = meta.get_field("title")
        self.assertEqual(title.fieldtype, "Data")
        self.assertEqual(title.length, 100)
        self.assertTrue(title.reqd)

        resource_type = meta.get_field("resource_type")
        self.assertEqual(resource_type.fieldtype, "Select")
        self.assertTrue(resource_type.reqd)
        self.assertEqual(
            {option for option in resource_type.options.splitlines() if option},
            {"employee", "equipment", "workplace", "room"},
        )
        self.assertEqual(resource_type.default, "equipment")

        color = meta.get_field("color")
        self.assertEqual(color.fieldtype, "Data")
        self.assertEqual(color.length, 7)

        self.assertEqual(meta.get_field("comment").fieldtype, "Text")
        self.assertEqual(meta.get_field("deletion_mark").fieldtype, "Check")

    def test_factory_make_kind(self):
        try:
            from beeone_app.tests.factories.services import make_resource_kind
        except ImportError as exc:
            self.fail(
                "make_resource_kind(**values) is required in "
                "beeone_app.tests.factories.services; import failed: "
                f"{exc}"
            )

        kind = make_resource_kind(
            title="Mechanics",
            resource_type="employee",
            comment="Workshop team",
        )

        self.assertTrue(kind.name)
        self.assertTrue(frappe.db.exists("Resource Kind", kind.name))
        self.assertEqual(kind.title, "Mechanics")
        self.assertEqual(kind.resource_type, "employee")
        self.assertEqual(kind.comment, "Workshop team")
        self.assertTrue(kind.code)
        self.assertEqual(len(kind.code), 9)
        self.assertTrue(kind.code.isdigit())
