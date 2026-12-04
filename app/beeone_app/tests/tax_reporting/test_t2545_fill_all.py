# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Заповнити все» of a Regulated Report and the workplace «Регламентована звітність» (user 2026-11-24): the period
from the dates, the requisites filled without the user, the VAT return filled from the registers with its checks and
sums, a line changed by hand kept on a refill, the form on the screen; the reports of the periods before HiveFirm are
«filed by the previous program»."""

from datetime import date, datetime, timedelta

import frappe
from frappe.beeone.registers.posting import Moment

from beeone_app.tax_reporting import fill, view
from beeone_app.tests.base import HiveFirmTestCase


def _vat_payer():
    from beeone_app.tests.factories.company import make_accounting_policy, make_organization

    import random

    organization = make_organization(vat_number="".join(random.choice("0123456789") for _ in range(12))).name
    for name in frappe.get_all("Accounting Policy", filters={"organization": organization}, pluck="name"):
        frappe.delete_doc("Accounting Policy", name, force=True, ignore_permissions=True)
    make_accounting_policy(organization=organization, valid_from="2026-01-01", tax_system="general", vat_payer=1,
                           vat_return_periodicity="month")
    return organization


def _put(register, organization, **values):
    from beeone_app.tests.factories.inventory import put_record

    moment = Moment(date(2026, 6, 10), timedelta(0), datetime(2026, 6, 10), "AAA")
    return put_record(register, "receipt", moment=moment, organization=organization, tax_period=date(2026, 6, 1), **values)


class TestFillAll(HiveFirmTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from beeone_app.tax_reporting.data.report_kinds import ensure_predefined

        ensure_predefined()
        frappe.db.commit()

    def test_the_period_follows_the_dates(self):
        doc = frappe._dict(periodicity="quarter", period_from=date(2026, 4, 1))
        fill.set_period(doc)
        self.assertEqual((doc.year, doc.period_number, doc.period_from, doc.period_to),
                         (2026, 2, date(2026, 4, 1), date(2026, 6, 30)))
        doc = frappe._dict(periodicity="month", year=2026, period_number=9)
        fill.set_period(doc)
        self.assertEqual((doc.period_from, doc.period_to), (date(2026, 9, 1), date(2026, 9, 30)))

    def _vat_return(self):
        from beeone_app.tests.factories.products import make_vat_rate

        organization = _vat_payer()
        rate = make_vat_rate().name
        _put("VAT Liabilities", organization, vat_rate=rate, operation_class="taxable_main", base=1000, vat_amount=200,
             registered=1, tax_document_type="Tax Invoice")
        _put("VAT Credit", organization, vat_rate=rate, credit_kind="full", erpn_reg_number="123", base=500,
             credit_vat=100)
        doc = frappe.get_doc({"doctype": "Regulated Report", "organization": organization, "report_kind": "vat_return",
                              "periodicity": "month", "period_from": "2026-06-01", "report_type": "original",
                              "posting_date": "2026-07-05"}).insert()
        return doc

    def test_the_vat_return_is_filled_and_checked_in_one_command(self):
        doc = self._vat_return()
        # what the user does not enter is filled at the write
        self.assertEqual((doc.year, doc.period_number, str(doc.period_to)), (2026, 6, "2026-06-30"))
        self.assertEqual((doc.regime, doc.vat_payer), ("llc_general", 1))
        self.assertTrue(doc.parameters_snapshot and doc.form_version)
        doc.fill_all()
        doc.reload()
        lines = {r.row_code: r.value for r in doc.rows}
        self.assertEqual((lines["1"], lines["10.1"], lines["16"], lines["17"], lines["20"]), (1000, 200, 100, 100, 100))
        self.assertEqual((doc.amount_to_pay, doc.amount_refund), (100, 0))
        self.assertEqual(str(doc.filing_deadline), "2026-07-20")
        codes = {c.check_code: c.result for c in doc.checks}
        self.assertEqual(codes["IDENTITY"], "Пройдено")
        self.assertEqual(codes["REQ-2"], "Попередження")  # no code of the tax authority yet
        self.assertIn(doc.status, ("checked", "filled"))
        html = view.render(doc)
        self.assertIn("Розділ I. Податкові зобов&apos;язання", html)
        self.assertIn("1 000,00", html)

    def test_a_line_changed_by_hand_stays_on_a_refill(self):
        doc = self._vat_return()
        doc.fill_all()
        doc.reload()
        row = next(r for r in doc.rows if r.row_code == "15")
        row.value, row.is_manual, row.source = 30, 1, "Розрахунок за ст. 198"
        doc.save()
        doc.fill_all()
        doc.reload()
        row = next(r for r in doc.rows if r.row_code == "15")
        self.assertEqual((row.value, row.is_manual), (30, 1))

    def test_the_workplace_marks_the_periods_before_beeone_app(self):
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tax_reporting.page.regulated_reporting import regulated_reporting as workplace

        organization = _vat_payer()
        frappe.db.set_single_value("BeeOne Settings", "regulated_reporting_from", "2026-06-01")
        clear_settings_cache()
        rows = workplace.obligations(organization, "2026-05-01", "2026-07-31")["rows"]
        vat = {r["period_label"]: r for r in rows if r["report_kind"] == "vat_return"}
        self.assertEqual(vat["квітень 2026"]["status"], "filed_elsewhere")
        self.assertEqual(vat["травень 2026"]["status"], "filed_elsewhere")
        self.assertEqual(vat["червень 2026"]["status"], "not_created")
        name = workplace.create_and_fill(organization, "vat_return", "month", 2026, 6)
        self.assertEqual(frappe.db.get_value("Regulated Report", name, "period_from").isoformat(), "2026-06-01")
        rows = workplace.obligations(organization, "2026-07-01", "2026-07-31")["rows"]
        self.assertEqual([r["report"] for r in rows if r["period_label"] == "червень 2026"], [name])


class TestVatCarry(HiveFirmTestCase):
    """The negative value of the previous accepted declaration joins the credit; its rest is carried on (as 1С)."""

    def test_the_carried_negative_value_is_not_lost(self):
        filler = TestFillAll()
        doc = filler._vat_return()  # June: liabilities 200, credit 100
        frappe.get_doc({"doctype": "Regulated Report", "organization": doc.organization, "report_kind": "vat_return",
                        "periodicity": "month", "period_from": "2026-05-01", "report_type": "original",
                        "posting_date": "2026-06-10", "status": "accepted",
                        "rows": [{"section": "III", "row_code": "22", "row_title": "carry", "value": 300}]}).insert()
        doc.fill_all()
        doc.reload()
        lines = {r.row_code: r.value for r in doc.rows}
        self.assertEqual((lines["10.1"], lines["16"], lines["19"], lines["16.1"], lines["17"], lines["18"], lines["22"]),
                         (200, 100, 300, 400, 0, 200, 200))
        self.assertEqual(doc.amount_to_pay, 0)
