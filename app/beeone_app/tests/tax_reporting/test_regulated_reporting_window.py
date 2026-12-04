"""«Регламентована звітність» in one window (user 2026-11-24): the year's list, the preview of a report, «Подано» with the
receipt, the correcting report."""

from beeone_app.tax_reporting.data import report_kinds
from beeone_app.tax_reporting.page.regulated_reporting import regulated_reporting as rr
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_organization


class TestOneWindow(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        report_kinds.ensure_predefined()
        self.org = make_organization().name
        self.report = rr.create_report(self.org, "hire_notice", "custom", period_from="2026-03-01", period_to="2026-03-31")

    def test_the_report_is_in_the_list_of_its_year(self):
        rows = rr.overview(self.org, 2026)["rows"]
        row = next(r for r in rows if r.get("report") == self.report)
        self.assertEqual((row["source"], row["report_kind"]), ("report", "hire_notice"))

    def test_preview_and_filing(self):
        p = rr.preview(self.report)
        self.assertIn("Повідомлення про прийняття", p["html"])
        self.assertTrue(p["can_file"])
        p = rr.mark_filed(self.report, "2026-04-02", "9012345678", 0)
        self.assertEqual((p["status"], p["docstatus"], p["filed_on"], p["dps_reg_number"]), ("sent", 1, "2026-04-02", "9012345678"))
        self.assertFalse(p["can_file"])
        self.assertTrue(p["can_accept"])
        self.assertEqual(rr.mark_filed(self.report, "2026-04-02", "9012345678", 1)["status"], "accepted")

    def test_correcting(self):
        rr.mark_filed(self.report, "2026-04-02", "1", 1)
        name = rr.make_correcting(self.report)
        import frappe

        doc = frappe.get_doc("Regulated Report", name)
        self.assertEqual((doc.report_type, doc.original_report, str(doc.period_from)), ("correcting", self.report, "2026-03-01"))
