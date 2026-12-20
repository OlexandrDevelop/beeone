# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3040, audit 2026-12-20 (ПКУ ст. 181, 186, 196, 199):

- the share of the credit «pro_rata» is calculated from the taxable operations of the previous year (199.2), recalculated by
  the actual share of the year in the December declaration (199.4: lines 4.x.1) and shown in Д5 (J0215726);
- the outside-scope supplies (196) and the services with the place of supply abroad (186.2) are in line 5 of the
  declaration (5.2), R50 = R51 (exempt) + the rest;
- the warning of the limit of the registration (181.1) of a non-payer of VAT on the general system."""

import json
import random
from datetime import date
from unittest.mock import patch

import frappe

from beeone_app.company import policy
from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.report.vat_return import vat_return
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_accounting_policy, make_organization
from beeone_app.tests.factories.counterparties import make_counterparty
from beeone_app.tests.factories.products import make_vat_rate
from beeone_app.tests.factories.sales import make_service_act
from beeone_app.tests.factories.tax_reporting import make_reporting_setting
from beeone_app.vat import pro_rata

HEAD = ("ВЛАДИСЛАВ ЧОРНОБАЙ", "3474613973")


def _person(organization, kind):
    return HEAD if kind == "head" else ("", "")


def _rate(percent, kind="taxable"):
    name = frappe.db.get_value("VAT Rate", {"rate": percent, "vat_kind": kind}, "name")
    return name or make_vat_rate(rate=percent, vat_kind=kind).name


def _payer(tax_system="general", vat_payer=1):
    organization = make_organization(vat_number="".join(random.choice("0123456789") for _ in range(12))).name
    for name in frappe.get_all("Accounting Policy", filters={"organization": organization}, pluck="name"):
        frappe.delete_doc("Accounting Policy", name, force=True, ignore_permissions=True)
    make_accounting_policy(organization=organization, valid_from="2025-01-01", tax_system=tax_system,
                           vat_payer=vat_payer, vat_return_periodicity="month" if vat_payer else None,
                           comment="ЄСВ: пільга, тест")
    return organization


def _sale(organization, amount, kind, day, counterparty=None, rate=1, vat=0):
    """A posted service act: `amount` is the total of the only row (without VAT for exempt / not_object kinds)."""
    from beeone_app.tests.factories.products import make_item

    vat_rate = _rate(20 if kind == "taxable" else 0, kind)
    item = make_item(vat_rate=vat_rate, item_type="service")
    row = {"item": item.name, "qty": 1, "uom_doctype": "UOM", "uom": item.stock_uom, "conversion_factor": 1,
           "price": amount - vat, "amount": amount - vat, "vat_rate": vat_rate, "vat_amount": vat, "total": amount}
    extra = {"counterparty": counterparty} if counterparty else {}
    return make_service_act(rows=[row], submit=True, organization=organization, posting_date=day,
                            exchange_rate=rate, **extra)


class TestOutsideScopeLines(BeeOneTestCase):
    """AC2: the lines 5 / 5.1 / 5.2 of the declaration from the sales documents."""

    def setUp(self):
        super().setUp()
        self.org = _payer()
        self.filters = {"periodicity": "month", "year": 2026, "period_number": 6, "report_type": "original",
                        "organization": self.org}

    def test_the_outside_scope_and_the_services_abroad_make_line_5_and_r50_is_r51_plus_the_rest(self):
        from beeone_app.tests.tax_reporting.test_vat_return_audit import _liability, _xml_fields

        resident = _sale(self.org, 300, "not_object", "2026-06-10")
        abroad = make_counterparty(is_nonresident=1).name
        _sale(self.org, 50, "not_object", "2026-06-12", counterparty=abroad, rate=40)  # 50 USD at 40 = 2000 UAH
        _sale(self.org, 999, "not_object", "2026-05-31")  # the previous period: not counted
        _liability(self.org, _rate(0, "exempt"), "exempt", 400)
        lines = vat_return.calculate(self.filters)
        self.assertEqual((lines["5"]["base"], lines["5.2"]["base"], lines["4"]["base"]), (300.0, 2000.0, 400.0))
        fields = _xml_fields(lines)
        self.assertEqual((fields["R50GA"], fields["R51GA"]), (2700.0, 400.0))
        self.assertEqual(fields["R50GA"], fields["R51GA"] + lines["5"]["base"] + lines["5.2"]["base"])
        # cancelling the posting takes the supply out of the line (the storno)
        resident.cancel()
        lines = vat_return.calculate(self.filters)
        self.assertEqual((lines["5"]["base"], lines["5.2"]["base"]), (0.0, 2000.0))
        self.assertEqual(_xml_fields(lines)["R50GA"], 2400.0)


class TestRegistrationLimit(BeeOneTestCase):
    """AC3: the warning of art. 181.1 for a non-payer of VAT on the general system."""

    def test_the_non_payer_on_the_general_system_over_the_limit_gets_the_warning(self):
        org = _payer("general", vat_payer=0)
        _sale(org, 600000, "taxable", "2026-03-10", vat=0)
        _sale(org, 500000, "taxable", "2026-09-10")
        _sale(org, 700000, "exempt", "2026-09-11")  # an exempt operation is not taxable: not counted
        self.assertEqual(policy.annual_income(org, "2026-12-20"), 1100000.0)
        warning = policy.vat_registration_warning(org, 0, "2026-12-20", "general")
        self.assertIn("1 000 000", warning)

    def test_no_warning_below_the_limit_for_a_payer_or_for_the_single_tax_payer(self):
        org = _payer("general", vat_payer=0)
        _sale(org, 900000, "taxable", "2026-03-10")
        _sale(org, 200000, "taxable", "2025-11-10")  # older than 12 months before December 2026: not counted
        self.assertEqual(policy.annual_income(org, "2026-12-20"), 900000.0)
        self.assertIsNone(policy.vat_registration_warning(org, 0, "2026-12-20", "general"))
        _sale(org, 500000, "taxable", "2026-10-10")
        self.assertIsNotNone(policy.vat_registration_warning(org, 0, "2026-12-20", "general"))
        self.assertIsNone(policy.vat_registration_warning(org, 1, "2026-12-20", "general"))
        self.assertIsNone(policy.vat_registration_warning(org, 0, "2026-12-20", "simplified_3"))


class TestProportion(BeeOneTestCase):
    """AC1: the share by the previous year, the annual recalculation and Д5."""

    def setUp(self):
        super().setUp()
        self.org = _payer()
        make_reporting_setting(organization=self.org, tax_office_code="2657", tax_office_name="ГУ ДПС У М.КИЄВІ")
        # 2025: taxable 6000, exempt 2000, outside the scope 2000 -> the share of 199.2 is 60 %
        _sale(self.org, 6000, "taxable", "2025-05-10")
        _sale(self.org, 2000, "exempt", "2025-06-10")
        _sale(self.org, 2000, "not_object", "2025-07-10")
        # 2026: taxable 5000, exempt 5000 -> the actual share is 50 %
        _sale(self.org, 5000, "taxable", "2026-04-10")
        _sale(self.org, 5000, "exempt", "2026-05-10")
        self.filters = {"periodicity": "month", "year": 2026, "period_number": 12, "report_type": "original",
                        "organization": self.org}

    def _credit(self, number="77", base=10000, credit=1200, non_credit=800, kind="pro_rata"):
        from datetime import datetime, timedelta

        from frappe.beeone.registers.posting import Moment

        from beeone_app.tests.factories.inventory import put_record

        moment = Moment(date(2026, 3, 10), timedelta(0), datetime(2026, 3, 10), "AAA")
        return put_record("VAT Credit", "receipt", moment=moment, organization=self.org, tax_period=date(2026, 3, 1),
                          vat_rate=_rate(20), credit_kind=kind, erpn_reg_number=number, base=base,
                          credit_vat=credit, non_credit_vat=non_credit, supplier_invoice_date=date(2026, 3, 5))

    def test_the_share_of_the_previous_year_is_199_2_and_without_it_the_first_period_is_199_3(self):
        self.assertEqual(pro_rata.credit_share(self.org, "2026-03-10"), (60.0, "199.2"))
        newcomer = _payer()
        _sale(newcomer, 3000, "taxable", "2026-02-10")
        _sale(newcomer, 1000, "exempt", "2026-02-11")
        _sale(newcomer, 9000, "exempt", "2026-03-11")
        self.assertEqual(pro_rata.credit_share(newcomer, "2026-03-20"), (75.0, "199.3"))
        self.assertEqual(pro_rata.credit_share(_payer(), "2026-03-20"), (None, None))

    def test_the_incoming_invoice_takes_the_calculated_share(self):
        doc = frappe.new_doc("Incoming Tax Invoice")
        doc.update({"organization": self.org, "credit_kind": "pro_rata", "erpn_reg_date": "2026-03-10"})
        doc.fill_credit_share()
        self.assertEqual(doc.credit_share, 60.0)
        # a share entered by hand stays
        doc.credit_share = 55
        doc.fill_credit_share()
        self.assertEqual(doc.credit_share, 55)

    def test_the_december_declaration_recalculates_the_credit_and_has_d5(self):
        # VAT 2000 of the purchase: 60 % credit 1200, 800 without the right
        self._credit()
        lines = vat_return.calculate(self.filters)
        # by the actual share 50 % the credit is 1000: 200 of the credit are returned to the liabilities (199.4)
        self.assertEqual((lines["F4.1.1B"]["vat_amount"], lines["F4.1.1A"]["base"]), (200.0, 1000.0))
        # the 800 without the right were the liabilities of March (line 4.1 of that declaration), not of December
        self.assertEqual(lines["F4.1B"]["vat_amount"], 0.0)
        self.assertEqual(lines["10.1"]["vat_amount"], 200.0)  # only line 4.1.1
        rows = vat_return.d5_rows(self.org, date(2026, 12, 1), date(2026, 12, 31))
        share = rows[0]
        self.assertEqual((share["table"], share["row"], share["total"], share["taxable"], share["share"]),
                         (1, 1, 10000.0, 5000.0, 50.0))
        adjustment = rows[1]
        self.assertEqual((adjustment["table"], adjustment["number"], adjustment["base"], adjustment["vat"]),
                         (2, "77", 1000.0, 200.0))
        # the other months have no recalculation and no Д5
        self.assertEqual(vat_return.d5_rows(self.org, date(2026, 6, 1), date(2026, 6, 30)), [])

    def test_the_decrease_of_the_share_is_negative_when_the_actual_share_is_higher(self):
        _sale(self.org, 20000, "taxable", "2026-08-10")  # the actual share 25000 / 30000 = 83.33 %
        self._credit()
        lines = vat_return.calculate(self.filters)
        # the credit by 83.33 % is 1666.60, taken 1200: the liabilities decrease by 466.60
        self.assertEqual(lines["F4.1.1B"]["vat_amount"], -466.6)

    def test_d5_is_a_file_of_the_package(self):
        self._credit()
        d1, d5 = vat_return.appendix_rows(self.filters)
        lines = {code: (v["vat_amount"] if v["vat_amount"] is not None else v["base"]) or 0.0
                 for code, v in vat_return.calculate(self.filters).items()}
        doc = frappe.get_doc({
            "doctype": "Regulated Report", "organization": self.org, "report_kind": "vat_return",
            "periodicity": "month", "year": 2026, "period_number": 12, "period_from": "2026-12-01",
            "period_to": "2026-12-31", "report_type": "original",
            "rows": [{"row_code": code, "value": value} for code, value in lines.items()],
            "appendix_rows": [{"appendix_code": "D5", "line_no": n, "data": json.dumps(row)}
                              for n, row in enumerate(d5, 1)],
        })
        with patch("beeone_app.tax_reporting.blanks.values._person", _person):
            files = [(name, *xml_export.parse(data)) for name, data in xml_export.report_files(doc)]
        self.assertEqual([f[1] for f in files], ["J0200126.xsd", "J0215726.xsd"])
        main, appendix = files[0][3], files[1][3]
        self.assertEqual((main["R411GA"], main["R411GB"], main["R90GB"], main["HD5"]),
                         ("1000", "200", "200", "1"))
        self.assertEqual((appendix["R011G4"], appendix["R011G5"], appendix["R011G6"], appendix["R011G7"]),
                         ("10000", "5000", "50.00", "50.00"))
        self.assertEqual((appendix["T2RXXXXG3S"], appendix["T2RXXXXG6"], appendix["T2RXXXXG9"]),
                         ({1: "77"}, {1: "1000.00"}, {1: "200.00"}))
        self.assertEqual((appendix["R02G6"], appendix["R02G9"]), ("1000", "200"))
