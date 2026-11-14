import frappe

from hivefirm.tests.base import HiveFirmTestCase


class TestOperationStructure(HiveFirmTestCase):
    def test_operation_fields(self):
        meta = frappe.get_meta("Operation")

        self.assertEqual(meta.module.lower(), "manufacturing")
        self.assertEqual(meta.title_field, "title")

        expected_fields = {
            "code": ("Data", 9, 0),
            "title": ("Data", 100, 1),
            "standard_time_minutes": ("Float", None, 0),
            "standard_rate": ("Currency", None, 0),
            "comment": ("Text", None, 0),
            "deletion_mark": ("Check", None, 0),
        }
        fields_by_name = {field.fieldname: field for field in meta.fields}

        for fieldname, (fieldtype, length, required) in expected_fields.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields_by_name)
                field = fields_by_name[fieldname]
                self.assertEqual(field.fieldtype, fieldtype)
                if length is not None:
                    self.assertEqual(int(field.length), length)
                self.assertEqual(field.reqd, required)

        self.assertEqual(fields_by_name["code"].unique, 1)
        self.assertEqual(int(fields_by_name["standard_rate"].precision), 2)

    def test_factory_make_operation(self):
        try:
            from hivefirm.tests.factories.manufacturing import make_operation
        except ImportError as error:
            self.fail(f"make_operation factory is unavailable: {error}")

        operation = make_operation(
            title="Різання заготовки",
            standard_time_minutes=12.5,
            standard_rate=240.75,
        )

        self.assertEqual(operation.doctype, "Operation")
        self.assertTrue(operation.name)
        self.assertEqual(operation.title, "Різання заготовки")
        self.assertEqual(operation.standard_time_minutes, 12.5)
        self.assertEqual(operation.standard_rate, 240.75)
        self.assertTrue(frappe.db.exists("Operation", operation.name))
