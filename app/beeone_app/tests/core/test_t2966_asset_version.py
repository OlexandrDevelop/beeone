import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import get_build_version
from frappe.utils.jinja_globals import include_script, include_style


class TestAssetVersion(IntegrationTestCase):
	def test_app_script_gets_version(self):
		v = get_build_version()
		html = include_script("/assets/x/js/a.js")
		self.assertIn(f'src="/assets/x/js/a.js?v={v}"', html)
		self.assertIn(f"/assets/x/js/a.js?v={v}", frappe.local.preload_assets["script"])

	def test_app_style_gets_version(self):
		v = get_build_version()
		self.assertIn(f'href="/assets/x/css/a.css?v={v}"', include_style("/assets/x/css/a.css"))

	def test_hashed_bundle_unchanged(self):
		html = include_script("/assets/frappe/dist/js/desk.bundle.ABC123.js")
		self.assertIn('src="/assets/frappe/dist/js/desk.bundle.ABC123.js"', html)

	def test_existing_query_kept(self):
		self.assertIn('src="/assets/x/a.js?z=1"', include_script("/assets/x/a.js?z=1"))
