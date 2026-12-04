"""The picker of a business unit keeps the type a document field asks for (user 2026-11-23: a customer order could
not be saved, the field «Підрозділ» offered warehouses and refused «Адміністрація» on save).

The choice filters of the document fields are {"unit_type": "department"} or {"unit_type": ["in", [...]]};
`business_unit.search_link` used to read only its own `unit_types` and ignored them.
"""

import frappe
from frappe.tests.utils import FrappeTestCase

from beeone_app.company.doctype.business_unit.business_unit import search_link
from beeone_app.tests.factories.company import make_business_unit


class TestBusinessUnitSearchTypes(FrappeTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        self.department = make_business_unit(unit_type="department").name
        self.warehouse = make_business_unit(unit_type="warehouse").name

    def found(self, filters):
        return {row[0] for row in search_link("Business Unit", "", "name", 0, 500, filters)}

    def test_a_department_field_offers_departments_only(self):
        found = self.found({"unit_type": "department", "deletion_mark": 0, "is_group": 0})
        self.assertIn(self.department, found)
        self.assertNotIn(self.warehouse, found)

    def test_a_warehouse_field_offers_warehouses_only(self):
        found = self.found({"unit_type": ["in", ["warehouse", "retail_store"]], "deletion_mark": 0})
        self.assertIn(self.warehouse, found)
        self.assertNotIn(self.department, found)

    def test_the_own_unit_types_parameter_still_works(self):
        found = self.found({"unit_types": ["department"]})
        self.assertIn(self.department, found)
        self.assertNotIn(self.warehouse, found)
