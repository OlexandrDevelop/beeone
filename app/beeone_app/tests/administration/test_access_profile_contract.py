"""Source expectations: docs/адміністрування/профілі-доступу.md."""
import frappe
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.administration import make_access_profile
from beeone_app.patches.t1007_access_profile_contract import execute


class TestAccessProfileContract(HiveFirmTestCase):
    def test_case_insensitive_name(self):
        make_access_profile(profile_name='Quality Profile')
        with self.assertRaises(frappe.ValidationError):
            make_access_profile(profile_name='quality profile')

    def test_roles_must_be_nonempty_distinct_and_application_roles(self):
        for roles in [[], [{'role':'Guest'}], [{'role':'System Manager'}], [{'role':'Менеджер з продажу'},{'role':'Менеджер з продажу'}]]:
            with self.subTest(roles=roles):
                with self.assertRaises(frappe.ValidationError):
                    make_access_profile(roles=roles)
        self.assertTrue(make_access_profile().roles)

    def test_access_kinds_cannot_repeat(self):
        with self.assertRaises(frappe.ValidationError):
            make_access_profile(access_kinds=[{'access_kind':'organization'},{'access_kind':'organization'}])

    def test_service_flags_cannot_grant_system_manager(self):
        with self.assertRaises(frappe.ValidationError):
            make_access_profile(is_supplied=1,supplied_id='administrator',roles=[{'role':'System Manager'}])
        doc = make_access_profile(is_supplied=1,supplied_id='administrator')
        self.assertFalse(doc.is_supplied)
        self.assertFalse(doc.supplied_id)

    def test_permissions(self):
        original = make_access_profile()
        for role in ['System Manager','Адміністратор','Відповідальний за групу доступу','Менеджер з продажу']:
            with self.subTest(role=role):
                with self.as_user([role]):
                    doc = frappe.get_doc('Access Profile',original.name)
                    if role=='Менеджер з продажу':
                        with self.assertRaises(frappe.PermissionError):
                            doc.check_permission('read')
                    else:
                        doc.check_permission('read')
                    doc.description = role
                    if role in ['System Manager','Адміністратор']:
                        doc.save()
                    else:
                        with self.assertRaises(frappe.PermissionError):
                            doc.save()

    def test_migration_preserves_role_children_and_identity(self):
        original = make_access_profile(profile_name='Migration profile')
        frappe.db.sql('ALTER TABLE "tabAccess Profile" ADD COLUMN IF NOT EXISTS "title" varchar(150)')
        # Before the upgrade every profile, the supplied ones included, had its name in title.
        frappe.db.sql('UPDATE "tabAccess Profile" SET "title" = "profile_name"')
        frappe.db.set_value('Access Profile',original.name,{'profile_name':None,'title':'Migration profile'},update_modified=False)
        roles = [(r.name,r.role) for r in original.roles]
        # Reproduce the actual pre-upgrade schema, not merely NULL new columns.
        for column in ['profile_name', 'is_supplied', 'supplied_id', 'role_profile']:
            frappe.db.sql(f'ALTER TABLE "tabAccess Profile" DROP COLUMN "{column}"')
        frappe.client_cache.delete_value('table_columns::tabAccess Profile')
        execute()
        first = frappe.get_doc('Access Profile',original.name)
        execute()
        second = frappe.get_doc('Access Profile',original.name)
        self.assertEqual(first.profile_name,'Migration profile')
        self.assertEqual(first.profile_name,second.profile_name)
        self.assertEqual(roles,[(r.name,r.role) for r in second.roles])
        self.assertEqual(frappe.db.get_value('Access Profile',original.name,'title'),'Migration profile')
