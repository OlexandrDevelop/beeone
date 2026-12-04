"""Contract expectations from docs/номенклатура/ставки-пдв.md."""
import frappe
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.products import make_vat_rate
from beeone_app.patches.t1009_vat_contract import execute


class TestVATContract(HiveFirmTestCase):
    def test_zero_exempt_and_not_object_are_distinct(self):
        # 0 % taxable is the predefined vat_0 (a taxable rate is unique by its value)
        a = frappe.get_doc('VAT Rate', 'vat_0')
        b = make_vat_rate(vat_name='Exempt', rate=0, vat_kind='exempt')
        c = make_vat_rate(vat_name='Not object', rate=0, vat_kind='not_object')
        self.assertEqual({a.vat_kind, b.vat_kind, c.vat_kind}, {'taxable', 'exempt', 'not_object'})
        self.assertEqual(len({a.vat_code, b.vat_code, c.vat_code}), 3)
        self.assertRegex(a.vat_code, r'^\d{3}$')
        for kind in ['exempt', 'not_object']:
            with self.assertRaises(frappe.ValidationError):
                make_vat_rate(vat_kind=kind, rate=5)

    def test_range_and_duplicate_taxable(self):
        self.assertTrue(frappe.db.exists('VAT Rate', {'name': 'vat_20', 'vat_kind': 'taxable', 'rate': 20}))
        with self.assertRaises(frappe.ValidationError):
            make_vat_rate(rate=20)
        make_vat_rate(rate=25)
        with self.assertRaises(frappe.ValidationError):
            make_vat_rate(rate=25)
        for rate in [-0.01, 100.01, 0.001]:
            with self.assertRaises(frappe.ValidationError):
                make_vat_rate(rate=rate)

    def test_used_and_supplied_rates_are_protected(self):
        original = make_vat_rate(rate=25)
        frappe.get_doc({'doctype': 'Contact', 'first_name': 'VAT contract link', 'links': [{'link_doctype': 'VAT Rate', 'link_name': original.name}]}).insert(ignore_permissions=True)
        original.rate = 21
        with self.assertRaises(frappe.ValidationError):
            original.save(ignore_permissions=True)
        original.reload()
        original.vat_name = 'Renamed'
        original.save(ignore_permissions=True)
        # the documented stable supplied identifier, created by the install (T-2609)
        supplied = frappe.get_doc('VAT Rate', 'vat_7')
        supplied.disabled = 1
        with self.assertRaises(frappe.ValidationError):
            supplied.save(ignore_permissions=True)

    def test_permissions(self):
        original = make_vat_rate(rate=25)
        for index, role in enumerate(['Керівник', 'Бухгалтер-обліковець', 'Менеджер з продажу', 'Закупівельник', 'Комірник', 'Касир', 'Технолог']):
            with self.subTest(role=role):
                with self.as_user([role]):
                    doc = frappe.get_doc('VAT Rate', original.name)
                    if role == 'Технолог':
                        with self.assertRaises(frappe.PermissionError):
                            doc.check_permission('read')
                    else:
                        doc.check_permission('read')
                    new = frappe.get_doc({'doctype': 'VAT Rate', 'vat_name': 'Role ' + str(index), 'vat_kind': 'taxable', 'rate': 30 + index})
                    if role in ['Керівник', 'Бухгалтер-обліковець']:
                        new.insert()
                    else:
                        with self.assertRaises(frappe.PermissionError):
                            new.insert()
                    doc.comment = role
                    if role in ['Керівник', 'Бухгалтер-обліковець']:
                        doc.save()
                    else:
                        with self.assertRaises(frappe.PermissionError):
                            doc.save()

    def legacy_columns(self):
        for field, typ in [('title','varchar(50)'), ('is_vat_free','smallint'), ('not_subject_to_vat','smallint'), ('deletion_mark','smallint')]:
            frappe.db.sql(f'ALTER TABLE "tabVAT Rate" ADD COLUMN IF NOT EXISTS "{field}" {typ}')
        for field in ['vat_code','vat_name','vat_kind','disabled']:
            frappe.db.sql(f'ALTER TABLE "tabVAT Rate" ALTER COLUMN "{field}" DROP NOT NULL')
        # the rates already on the site (the test bootstrap's default rate) had their name in the legacy title
        frappe.db.sql('UPDATE "tabVAT Rate" SET "title" = "vat_name" WHERE "title" IS NULL')
        # … and their kind in the legacy flags (the predefined «Без ПДВ» and «Не об'єкт» of a new site, T-2609)
        frappe.db.sql('UPDATE "tabVAT Rate" SET "is_vat_free" = CASE WHEN "vat_kind" = \'exempt\' THEN 1 ELSE 0 END WHERE "is_vat_free" IS NULL')
        frappe.db.sql('UPDATE "tabVAT Rate" SET "not_subject_to_vat" = CASE WHEN "vat_kind" = \'not_object\' THEN 1 ELSE 0 END WHERE "not_subject_to_vat" IS NULL')
        frappe.client_cache.delete_value('table_columns::tabVAT Rate')

    def test_migration_preserves_identity_and_references(self):
        self.legacy_columns()
        original = make_vat_rate(vat_name='Old exempt', rate=0, vat_kind='exempt')
        contact = frappe.get_doc({'doctype': 'Contact', 'first_name': 'Migration reference', 'links': [{'link_doctype': 'VAT Rate', 'link_name': original.name}]}).insert(ignore_permissions=True)
        frappe.db.set_value('VAT Rate', original.name, {'vat_code': None, 'vat_name': None, 'vat_kind': None, 'disabled': None, 'title': 'Old exempt', 'is_vat_free': 1, 'not_subject_to_vat': 0, 'deletion_mark': 1}, update_modified=False)
        # Reproduce the actual pre-upgrade schema, not merely NULL new columns.
        for column in ['vat_code', 'vat_name', 'vat_kind', 'disabled']:
            frappe.db.sql(f'ALTER TABLE "tabVAT Rate" DROP COLUMN "{column}"')
        frappe.client_cache.delete_value('table_columns::tabVAT Rate')
        execute()
        first = frappe.db.get_value('VAT Rate', original.name, ['vat_code','vat_name','vat_kind','disabled'], as_dict=True)
        execute()
        self.assertEqual(first, frappe.db.get_value('VAT Rate', original.name, ['vat_code','vat_name','vat_kind','disabled'], as_dict=True))
        self.assertEqual(first.vat_name, 'Old exempt')
        self.assertEqual(first.vat_kind, 'exempt')
        self.assertEqual(first.disabled, 1)
        self.assertEqual(frappe.get_doc('Contact',contact.name).links[0].link_name,original.name)
        self.assertEqual(frappe.db.get_value('VAT Rate',original.name,'title'),'Old exempt')

    def test_ambiguous_flags_stop_migration_before_mutation(self):
        self.legacy_columns()
        original = make_vat_rate(vat_name='Ambiguous',rate=0,vat_kind='exempt')
        frappe.db.set_value('VAT Rate',original.name,{'vat_code':None,'is_vat_free':1,'not_subject_to_vat':1},update_modified=False)
        with self.assertRaisesRegex(frappe.ValidationError,'ambiguous VAT kind'):
            execute()
        self.assertIsNone(frappe.db.get_value('VAT Rate',original.name,'vat_code'))

    def test_database_enforces_taxable_uniqueness(self):
        from psycopg2.errors import UniqueViolation
        self.assertTrue(frappe.db.exists('VAT Rate', {'vat_kind': 'taxable', 'rate': 20}))
        execute()
        frappe.db.savepoint('duplicate_vat')
        with self.assertRaises(UniqueViolation):
            table = frappe.qb.DocType('VAT Rate')
            frappe.qb.into(table).columns('name', 'vat_code', 'vat_name', 'vat_kind', 'rate').insert('duplicate-vat', '999', 'Duplicate VAT', 'taxable', 20).run()
        frappe.db.rollback(save_point='duplicate_vat')
