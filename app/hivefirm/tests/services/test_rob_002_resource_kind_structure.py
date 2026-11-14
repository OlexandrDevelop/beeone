import frappe

from hivefirm.tests.base import HiveFirmTestCase
from hivefirm.tests.factories.services import make_resource_kind


class TestResourceKindStructure(HiveFirmTestCase):
    def test_resource_kind_fields(self):
        meta = frappe.get_meta("Resource Kind")

        self.assertEqual(meta.module, "Services")
        self.assertEqual(meta.title_field, "title")

        title = meta.get_field("title")
        self.assertEqual(title.fieldtype, "Data")
        self.assertEqual(title.length, 100)
        self.assertTrue(title.reqd)

        resource_type = meta.get_field("resource_type")
        self.assertEqual(resource_type.fieldtype, "Select")
        self.assertTrue(resource_type.reqd)
        self.assertEqual(
            {option for option in resource_type.options.splitlines() if option},
            {"employee", "equipment"},
        )

        self.assertEqual(meta.get_field("comment").fieldtype, "Text")
        self.assertEqual(meta.get_field("deletion_mark").fieldtype, "Check")

    def test_factory_make_kind(self):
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
