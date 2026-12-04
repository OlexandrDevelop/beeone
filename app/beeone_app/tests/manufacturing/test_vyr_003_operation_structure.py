import frappe
from beeone_app.tests.base import HiveFirmTestCase


class TestOperationStructure(HiveFirmTestCase):
    def test_operation_fields(self):
        meta = frappe.get_meta("Operation")

        self.assertEqual(meta.module.lower(), "manufacturing")
        self.assertEqual(meta.title_field, "title")

        fields_by_name = {field.fieldname: field for field in meta.fields}

        self.assertNotIn("standard_time_minutes", fields_by_name, "Surrogate field 'standard_time_minutes' must not exist; use 'norm_hours'")
        self.assertNotIn("standard_rate", fields_by_name, "Surrogate field 'standard_rate' must not exist; use 'rate'")

        expected_fields = {
            "code": ("Data", 9, 0),
            "title": ("Data", 150, 1),
            "item": ("Link", None, 0),
            "norm_hours": ("Float", None, 1),
            "rate": ("Currency", None, 1),
            "resource_kind": ("Link", None, 0),
            "work_kind": ("Link", None, 0),
            "description": ("Text", None, 0),
            "deletion_mark": ("Check", None, 0),
        }

        for fieldname, (fieldtype, length, required) in expected_fields.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields_by_name, f"Field '{fieldname}' missing from Operation")
                field = fields_by_name[fieldname]
                self.assertEqual(field.fieldtype, fieldtype)
                if length is not None:
                    self.assertEqual(int(field.length), length)
                self.assertEqual(field.reqd, required)

        self.assertEqual(fields_by_name["code"].unique, 1)
        self.assertEqual(fields_by_name["title"].unique, 1)
        self.assertEqual(int(fields_by_name["rate"].precision), 2)

    def test_factory_make_operation(self):
        try:
            from beeone_app.tests.factories.manufacturing import make_operation
        except ImportError as error:
            self.fail(f"make_operation factory is unavailable: {error}")

        operation = make_operation(
            title="Різання заготовки (тест)",
            norm_hours=1.5,
            rate=250.00,
        )

        self.assertEqual(operation.doctype, "Operation")
        self.assertTrue(operation.name)
        self.assertEqual(operation.title, "Різання заготовки (тест)")
        self.assertEqual(float(operation.norm_hours), 1.5)
        self.assertEqual(float(operation.rate), 250.00)
        self.assertTrue(frappe.db.exists("Operation", operation.name))
