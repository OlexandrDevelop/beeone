"""Independent expectations from docs/ціноутворення/види-знижок.md.

The obsolete CIN-007 task is not an expectation source.
"""
import json
from pathlib import Path
import frappe
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.pricing import make_discount_type
from beeone_app.patches.t1011_discount_contract import execute


class TestDiscountContract(HiveFirmTestCase):
    def test_documented_fields(self):
        source = Path(__file__).parents[2] / 'pricing/doctype/discount_type/discount_type.json'
        fields = {f['fieldname']: f for f in json.loads(source.read_text())['fields']}
        self.assertEqual(set(fields), {'code', 'title', 'nature', 'percent', 'comment', 'disabled'})
        self.assertEqual(fields['code']['length'], 9)
        self.assertTrue(fields['code']['read_only'])
        self.assertEqual(fields['nature']['options'].splitlines(), ['discount', 'markup'])
        self.assertEqual(fields['title']['length'], 100)

    def test_discount_range(self):
        for nature, valid, invalid in [('discount', [0.01, 100], [0, -1, 100.01, 0.001]), ('markup', [0.01, 999.99], [0, -1, 1000, 0.001])]:
            for number in valid:
                self.assertEqual(make_discount_type(nature=nature, percent=number).percent, number)
            for number in invalid:
                with self.subTest(nature=nature, number=number):
                    with self.assertRaises(frappe.ValidationError):
                        make_discount_type(nature=nature, percent=number)

    def test_automatic_code_and_copy(self):
        original = make_discount_type()
        copied = frappe.copy_doc(original)
        copied.title += ' (копія)'
        copied.insert(ignore_permissions=True)
        self.assertNotEqual(original.code, copied.code)
        self.assertRegex(original.code, r'^\d{9}$')
        original.code = '999999999'
        with self.assertRaises(frappe.ValidationError):
            original.save(ignore_permissions=True)

    def test_permissions(self):
        original = make_discount_type()
        for role in ['Керівник', 'Менеджер з цін', 'Менеджер з продажу', 'Закупівельник']:
            with self.subTest(role=role):
                with self.as_user([role]):
                    if role in ['Керівник', 'Менеджер з цін', 'Менеджер з продажу']:
                        frappe.get_doc('Discount Type', original.name).check_permission('read')
                    else:
                        with self.assertRaises(frappe.PermissionError):
                            frappe.get_doc('Discount Type', original.name).check_permission('read')
                    new = frappe.get_doc({'doctype': 'Discount Type', 'title': 'Role test ' + role, 'nature': 'discount', 'percent': 10})
                    if role in ['Керівник', 'Менеджер з цін']:
                        new.insert()
                        new.percent = 11
                        new.save()
                        new.disabled = 1
                        if role == 'Керівник':
                            new.save()
                        else:
                            with self.assertRaises(frappe.PermissionError):
                                new.save()
                    else:
                        with self.assertRaises(frappe.PermissionError):
                            new.insert()

    def test_used_nature_is_immutable(self):
        original = make_discount_type()
        frappe.get_doc({'doctype': 'Contact', 'first_name': 'Contract reference', 'links': [{'link_doctype': 'Discount Type', 'link_name': original.name}]}).insert(ignore_permissions=True)
        original.nature = 'markup'
        with self.assertRaises(frappe.ValidationError):
            original.save(ignore_permissions=True)

    def legacy_columns(self):
        # Only PostgreSQL test stack; DDL rolls back with the test transaction.
        for column, typ in [('discount_method', 'varchar(140)'), ('value', 'numeric(21,9)'), ('is_markup', 'smallint'), ('deletion_mark', 'smallint')]:
            frappe.db.sql(f'ALTER TABLE "tabDiscount Type" ADD COLUMN IF NOT EXISTS "{column}" {typ}')
        for column in ['code', 'nature', 'percent', 'disabled']:
            frappe.db.sql(f'ALTER TABLE "tabDiscount Type" ALTER COLUMN "{column}" DROP NOT NULL')
        frappe.client_cache.delete_value('table_columns::tabDiscount Type')

    def test_migration_preserves_rows(self):
        self.legacy_columns()
        original = make_discount_type()
        contact = frappe.get_doc({'doctype': 'Contact', 'first_name': 'Migration reference', 'links': [{'link_doctype': 'Discount Type', 'link_name': original.name}]}).insert(ignore_permissions=True)
        frappe.db.set_value('Discount Type', original.name, {'code': None, 'nature': None, 'percent': None, 'disabled': None, 'discount_method': 'percent', 'value': 15, 'is_markup': 1, 'deletion_mark': 1}, update_modified=False)
        # Reproduce the actual pre-upgrade schema, not merely NULL new columns.
        for column in ['code', 'nature', 'percent', 'disabled']:
            frappe.db.sql(f'ALTER TABLE "tabDiscount Type" DROP COLUMN "{column}"')
        frappe.client_cache.delete_value('table_columns::tabDiscount Type')
        execute()
        first = frappe.db.get_value('Discount Type', original.name, ['name', 'title', 'code', 'nature', 'percent', 'disabled'], as_dict=True)
        execute()
        second = frappe.db.get_value('Discount Type', original.name, ['name', 'title', 'code', 'nature', 'percent', 'disabled'], as_dict=True)
        self.assertEqual(first, second)
        self.assertEqual(first.name, original.name)
        self.assertEqual(frappe.get_doc('Contact', contact.name).links[0].link_name, original.name)
        self.assertEqual(first.title, original.title)
        self.assertEqual(first.nature, 'markup')
        self.assertEqual(first.percent, 15)
        self.assertEqual(first.disabled, 1)
        self.assertRegex(first.code, r'^\d{9}$')
        self.assertEqual(frappe.db.get_value('Discount Type', original.name, 'value'), 15)

    def test_amount_conflict(self):
        self.legacy_columns()
        original = make_discount_type()
        frappe.db.set_value('Discount Type', original.name, {'discount_method': 'amount', 'value': 150, 'code': None}, update_modified=False)
        with self.assertRaisesRegex(frappe.ValidationError, 'cannot be converted'):
            execute()
        self.assertIsNone(frappe.db.get_value('Discount Type', original.name, 'code'))
        self.assertEqual(frappe.db.get_value('Discount Type', original.name, 'value'), 150)
