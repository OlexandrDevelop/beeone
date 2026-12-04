"""T-2574 contracts: six 2026 State Statistics kinds and XSD exports."""
import frappe

from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.data import report_kinds
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_organization, make_responsible_person
from beeone_app.tests.factories.ledger import make_ledger_entry
from beeone_app.tests.factories.ledger import make_ledger_account
from beeone_app.tests.factories.tax_reporting import make_reporting_setting


KINDS = {
    "stat_wage_debt": ("S02", "201", "04", "month"), "stat_investments": ("S10", "002", "19", "quarter"),
    "stat_wholesale": ("S06", "013", "18", "quarter"), "stat_retail_stock": ("S06", "003", "21", "quarter"),
    "stat_services_trade": ("S05", "009", "13", "quarter"), "stat_ict": ("S13", "001", "13", "year"),
}


def report(kind, org, rows=None):
    periodicity = KINDS[kind][3]
    end = "2026-10-31" if periodicity == "month" else "2026-12-31" if periodicity == "year" else "2026-09-30"
    start = "2026-10-01" if periodicity == "month" else "2026-01-01"
    return frappe._dict({"doctype": "Regulated Report", "report_kind": kind, "organization": org,
                         "periodicity": periodicity, "year": 2026, "period_number": 3,
                         "period_from": start, "period_to": end, "report_type": "original", "rows": rows or [],
                         "flags": frappe._dict()})


class TestT2574Statistics(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization(legal_address="01001 місто Київ, вул. Хрещатик 1").name
        make_reporting_setting(organization=self.org, tax_office_code="2657", tax_office_name="ГУ ДПС У М.КИЄВІ")
        make_responsible_person(organization=self.org, person_name="Керівник Тестовий")
        for code in ("151", "152", "361", "631", "64", "702", "281"):
            if not frappe.db.exists("Ledger Account", code):
                make_ledger_account(code=code)

    def test_kind_contracts(self):
        for code, expected in KINDS.items():
            row = report_kinds.BY_CODE[code]
            self.assertEqual((row["form_code"], row["form_sub"], row["form_version"], row["periodicity"]), expected)
            self.assertEqual((row["recipient"], row["payment_days"], row["signer_role"]), ("Держстат", None, "Керівник"))

    def test_zero_xml_passes_each_xsd(self):
        for kind in KINDS:
            files = xml_export.report_files(report(kind, self.org))
            self.assertEqual(len(files), 1)
            self.assertEqual(xml_export.parse(files[0][1])[0], report_kinds.BY_CODE[kind]["xsd_name"])

    def test_wage_debt_warning_when_empty(self):
        from beeone_app.tax_reporting.forms import stat_wage_debt
        result = stat_wage_debt.run_controls({"organization": self.org, "date_from": "2026-10-01", "date_to": "2026-10-31"})
        self.assertIn("Заборгованості немає — 3-борг не подається", result[0]["message"])

    def test_investments_exclude_internal_15_transfer(self):
        from beeone_app.tax_reporting.forms import stat_investments
        make_ledger_entry("152", "631", 120000, self.org, "2026-06-30")
        make_ledger_entry("152", "151", 50000, self.org, "2026-06-30")
        rows = stat_investments.execute({"organization": self.org, "date_from": "2026-04-01", "date_to": "2026-06-30"})[1]
        self.assertEqual(next(row["value"] for row in rows if row["line_code"] == "machines"), 120.0)

    def test_wholesale_is_702_without_vat_and_retail(self):
        from beeone_app.tax_reporting.forms import stat_wholesale
        make_ledger_entry("361", "702", 12000, self.org, "2026-06-30")
        make_ledger_entry("702", "64", 2000, self.org, "2026-06-30")
        rows = stat_wholesale.execute({"organization": self.org, "date_from": "2026-04-01", "date_to": "2026-06-30"})[1]
        self.assertEqual(next(row["value"] for row in rows if row["line_code"] == "turnover"), 10.0)
