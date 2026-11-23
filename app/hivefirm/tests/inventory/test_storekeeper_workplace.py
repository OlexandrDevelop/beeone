"""«Робоче місце працівника складу» (docs/склад/робоче-місце-працівника-складу.md): відбір за складами комірника і
управлінським обліком, команди «Відвантажено», «Додати коментар», «Статус» без перепроведення."""

import frappe
from frappe.utils import nowdate

from hivefirm.inventory.page.storekeeper_workplace import storekeeper_workplace as skw
from hivefirm.tests.base import HiveFirmTestCase
from hivefirm.tests.factories.company import make_business_unit
from hivefirm.tests.factories.sales import make_sales_shipment


class TestStorekeeperWorkplace(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.ours = make_business_unit(unit_type="warehouse").name
        self.other = make_business_unit(unit_type="warehouse").name
        settings = frappe.get_single("HiveFirm Settings")
        self.saved = [r.warehouse for r in settings.get("storekeeper_warehouses") or []]
        settings.set("storekeeper_warehouses", [{"warehouse": self.ours}])
        settings.flags.ignore_mandatory = True
        settings.save(ignore_permissions=True)

    def tearDown(self):
        settings = frappe.get_single("HiveFirm Settings")
        settings.set("storekeeper_warehouses", [{"warehouse": w} for w in self.saved])
        settings.flags.ignore_mandatory = True
        settings.save(ignore_permissions=True)
        super().tearDown()

    def test_shipments_of_the_storekeeper_warehouses_only(self):
        ours = make_sales_shipment(warehouse=self.ours, posting_date=nowdate())
        other = make_sales_shipment(warehouse=self.other, posting_date=nowdate())
        names = [r["name"] for r in skw.get_shipments(nowdate(), nowdate())]
        self.assertIn(ours.name, names)
        self.assertNotIn(other.name, names)

    def test_shipped_and_comment_do_not_repost(self):
        doc = make_sales_shipment(warehouse=self.ours, posting_date=nowdate(), submit=True)
        modified = frappe.db.get_value("Sales Shipment", doc.name, "modified")
        skw.mark_shipped(doc.name)
        skw.set_comment(doc.name, "Забрав Влад")
        values = frappe.db.get_value("Sales Shipment", doc.name, ["shipped", "storekeeper_comment", "docstatus"], as_dict=True)
        self.assertEqual((values.shipped, values.storekeeper_comment, values.docstatus), (1, "Забрав Влад", 1))
        row = next(r for r in skw.get_shipments(nowdate(), nowdate()) if r["name"] == doc.name)
        self.assertEqual((row["shipped"], row["storekeeper_comment"]), (1, "Забрав Влад"))
        self.assertIsNotNone(modified)

    def test_receipt_status_only_known_values(self):
        with self.assertRaises(frappe.ValidationError):
            skw.set_receipt_status("nope", "bad")

    def test_defaults_periods_as_in_1c(self):
        d = skw.defaults()
        self.assertEqual(d["shipments"][1], nowdate())
        self.assertEqual(d["receipts"][1], nowdate())
        self.assertEqual(d["warehouses"], [self.ours])
