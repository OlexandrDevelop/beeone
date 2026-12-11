# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2818, audit 2026-12-11: the lines of the VAT return by the form of наказ МФУ № 21 у ред. № 400 (J0200126).

- the credit by rate in 10.1 / 10.2 / 10.3, the import by a customs declaration in 11, the base of 10.1 of 20 % only;
- the export at 0 % in 2.1, the exempt export in 2.2, the other 0 % in 3, the exempt supplies in 5 / 5.1;
- the whole VAT of a tax invoice without the full right to the credit in 10 and its compensating liabilities in 4.x;
- 19.1 the negative value over the sum of art. 200¹.3, 20 / 20.1 / 20.2 / 20.2.1 / 20.3 / 21 and Д3;
- the уточнюючий розрахунок J0217026 and the declaration of an individual entrepreneur F0200126 (built and validated by
  the XSD of ДПС, `xml_export.build`);
- the 365 days of the right to the credit from the date of the tax invoice and the credit period chosen within them."""

import json
import random
from datetime import date, datetime, timedelta
from unittest.mock import patch

import frappe
from frappe.beeone.registers.posting import Moment

from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.blanks import values
from beeone_app.tax_reporting.report.vat_return import vat_return
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories import make_tag

PERIOD = date(2026, 6, 1)
FILTERS = {"periodicity": "month", "year": 2026, "period_number": 6, "report_type": "original"}
HEAD = ("ВЛАДИСЛАВ ЧОРНОБАЙ", "3474613973")


def _person(organization, kind):
    return HEAD if kind == "head" else ("", "")


def _vat_payer(**values):
    from beeone_app.tests.factories.company import make_accounting_policy, make_organization

    organization = make_organization(vat_number="".join(random.choice("0123456789") for _ in range(12)),
                                     **values).name
    for name in frappe.get_all("Accounting Policy", filters={"organization": organization}, pluck="name"):
        frappe.delete_doc("Accounting Policy", name, force=True, ignore_permissions=True)
    make_accounting_policy(organization=organization, valid_from="2026-01-01", tax_system="general", vat_payer=1,
                           vat_return_periodicity="month", comment="ЄСВ: пільга, тест")
    return organization


def _rate(percent, kind="taxable"):
    from beeone_app.tests.factories.products import make_vat_rate

    name = frappe.db.get_value("VAT Rate", {"rate": percent, "vat_kind": kind}, "name")
    return name or make_vat_rate(rate=percent, vat_kind=kind).name


def _put(register, organization, movement="receipt", **values):
    from beeone_app.tests.factories.inventory import put_record

    moment = Moment(date(2026, 6, 10), timedelta(0), datetime(2026, 6, 10), "AAA")
    return put_record(register, movement, moment=moment, organization=organization, tax_period=PERIOD, **values)


def _credit(organization, percent, base, credit, non_credit=0.0, kind="full", document=None, number="123",
            movement="receipt"):
    _put("VAT Credit", organization, movement, vat_rate=_rate(percent), credit_kind=kind, erpn_reg_number=number,
         base=base, credit_vat=credit, non_credit_vat=non_credit, tax_document=document)


def _liability(organization, rate, klass, base, vat=0.0, counterparty=None):
    _put("VAT Liabilities", organization, vat_rate=rate, operation_class=klass, base=base, vat_amount=vat, registered=1,
         tax_document_type="Tax Invoice", counterparty=counterparty)


def _counterparty(nonresident=0):
    from beeone_app.tests.factories.counterparties import make_counterparty

    return make_counterparty(is_nonresident=nonresident, itn="".join(random.choice("0123456789") for _ in range(12))).name


def _import_invoice(organization):
    """An incoming tax invoice of the kind «Імпорт» (only its kind is read by the report)."""
    doc = frappe.new_doc("Incoming Tax Invoice")
    doc.update({"name": "ВПН-T2818-" + make_tag(), "organization": organization, "operation_kind": "import",
                "credit_kind": "full", "posting_date": "2026-06-10", "erpn_reg_date": "2026-06-10",
                "supplier_invoice_date": "2026-06-10", "exchange_rate": 1})
    doc.db_insert()
    return doc.name


def _xml_fields(lines):
    """The R… elements of the declaration made from the lines of the report (the XML and the printed blank)."""
    flat = {code: (v["vat_amount"] if v["vat_amount"] is not None else v["base"]) or 0.0 for code, v in lines.items()}
    return {field: round(sum(flat.get(c, 0.0) for c in codes), 2) for field, codes in values.VAT_FIELDS.items()}


class TestVatReturnLines(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.org = _vat_payer()
        self.filters = {**FILTERS, "organization": self.org}

    def test_the_credit_goes_by_rate_the_import_to_line_11_and_the_part_without_the_right_to_line_4(self):
        _liability(self.org, _rate(20), "taxable_main", 10000, 2000)
        _credit(self.org, 20, 1000, 200)
        _credit(self.org, 7, 100, 7)
        _credit(self.org, 14, 100, 14)
        _credit(self.org, 20, 5000, 1000, document=_import_invoice(self.org), number="UA100000/2026/000001")
        _credit(self.org, 20, 1000, 150, 50, kind="pro_rata")
        _credit(self.org, 20, 500, 0, 100, kind="none")
        _credit(self.org, 20, 100, 20, movement="expense")  # a received adjustment calculation: -100 / -20
        lines = vat_return.calculate(self.filters)
        got = {code: lines[code]["base"] if code.endswith("A") else lines[code]["vat_amount"] for code in (
            "F10.1A", "F10.1B", "F10.2A", "F10.2B", "F10.3A", "F10.3B", "F11.1A", "F11.1B", "F14A", "F14B",
            "F4.1A", "F4.1B")}
        self.assertEqual(got, {"F10.1A": 2500.0, "F10.1B": 500.0, "F10.2A": 100.0, "F10.2B": 7.0, "F10.3A": 100.0,
                               "F10.3B": 14.0, "F11.1A": 5000.0, "F11.1B": 1000.0, "F14A": -100.0, "F14B": -20.0,
                               "F4.1A": 750.0, "F4.1B": 150.0})
        # the whole VAT is the credit; the part without the right is a liability of line 4 (line 9 of the form)
        self.assertEqual(lines["13"]["vat_amount"], 1501.0)
        self.assertEqual(lines["10.1"]["vat_amount"], 2150.0)
        self.assertEqual(lines["10.1"]["exact"], 2000.0)
        self.assertEqual(lines["18"]["vat_amount"], 0.0)
        self.assertEqual(lines["17"]["vat_amount"], 649.0)
        fields = _xml_fields(lines)
        self.assertEqual({k: fields[k] for k in ("R101GA", "R101GB", "R102GA", "R102GB", "R103GA", "R103GB", "R111GA",
                                                  "R111GB", "R41GA", "R41GB", "R140GB", "R90GB")},
                         {"R101GA": 2500.0, "R101GB": 500.0, "R102GA": 100.0, "R102GB": 7.0, "R103GA": 100.0,
                          "R103GB": 14.0, "R111GA": 5000.0, "R111GB": 1000.0, "R41GA": 750.0, "R41GB": 150.0,
                          "R140GB": -20.0, "R90GB": 2150.0})

    def test_d1_has_the_whole_vat_without_the_import_and_vat_2_holds(self):
        supplier = _counterparty()
        _liability(self.org, _rate(20), "taxable_main", 1000, 200, counterparty=supplier)
        _put("VAT Credit", self.org, vat_rate=_rate(20), credit_kind="pro_rata", erpn_reg_number="9", base=1000,
             credit_vat=150, non_credit_vat=50, counterparty=supplier)
        _credit(self.org, 20, 5000, 1000, document=_import_invoice(self.org), number="UA100000/2026/000002")
        d1, d5 = vat_return.appendix_rows(self.filters)
        self.assertEqual(d5, [])
        purchase = [r for r in d1 if r["section"] == "purchase"]
        self.assertEqual([(r["base"], r["vat"]) for r in purchase], [(1000.0, 200.0)])
        lines = vat_return.calculate(self.filters)
        checks = {c["check_code"]: c for c in vat_return._appendix_checks(lines, d1)}
        self.assertEqual((checks["VAT-1"]["result"], checks["VAT-2"]["result"]), (vat_return.PASSED, vat_return.PASSED))
        self.assertEqual(set(vat_return.build_appendices(self.filters)), {"D1"})

    def test_the_export_the_other_zero_rate_and_the_exempt_supplies(self):
        zero, exempt, outside = _rate(0), _rate(0, "exempt"), _rate(0, "not_object")
        abroad = _counterparty(nonresident=1)
        _liability(self.org, zero, "zero_export", 600)
        _liability(self.org, zero, "zero_other", 80, counterparty=abroad)  # a supply to a non-resident is an export
        _liability(self.org, zero, "zero_other", 400)
        _liability(self.org, exempt, "exempt", 700, counterparty=abroad)
        _liability(self.org, exempt, "exempt", 300)
        _liability(self.org, outside, "not_object", 50)
        fields = _xml_fields(vat_return.calculate(self.filters))
        self.assertEqual({k: fields[k] for k in ("R21GA", "R22GA", "R30GA", "R50GA", "R51GA")},
                         {"R21GA": 680.0, "R22GA": 700.0, "R30GA": 400.0, "R50GA": 350.0, "R51GA": 300.0})

    def test_a_tax_invoice_at_zero_rate_to_a_non_resident_is_an_export(self):
        row = frappe._dict(vat_rate=_rate(0))
        export = frappe.get_doc({"doctype": "Tax Invoice", "counterparty": _counterparty(nonresident=1)})
        domestic = frappe.get_doc({"doctype": "Tax Invoice", "counterparty": _counterparty()})
        self.assertEqual((export.operation_class(row), domestic.operation_class(row)), ("zero_export", "zero_other"))
        self.assertEqual(export.operation_class(frappe._dict(vat_rate=_rate(20))), "taxable_main")

    def _manual(self, **rows):
        doc = frappe.get_doc({"doctype": "Regulated Report", "organization": self.org, "report_kind": "vat_return",
                              "periodicity": "month", "period_from": "2026-06-01", "report_type": "original",
                              "posting_date": "2026-07-05",
                              "rows": [{"section": "III", "row_code": code, "row_title": code, "value": value,
                                        "is_manual": 1, "source": "СЕА ПДВ"} for code, value in rows.items()]})
        return doc.insert(ignore_permissions=True)

    def test_the_negative_value_within_the_sum_of_art_200_1_3_goes_to_lines_20(self):
        from beeone_app.tax_reporting.data.report_kinds import ensure_predefined

        ensure_predefined()
        _liability(self.org, _rate(20), "taxable_main", 1000, 200)
        _credit(self.org, 20, 6000, 1200)
        lines = vat_return.calculate(self.filters)
        # without the sum of art. 200¹.3 the whole negative value is over it and is carried forward (19.1 → 21)
        self.assertEqual([lines[c]["vat_amount"] for c in ("18", "F19.1", "F20", "F20.3", "22")],
                         [1000.0, 1000.0, 0.0, 0.0, 1000.0])
        self._manual(**{"F19.1G3": 600, "21": 300, "F20.1": 100})
        lines = vat_return.calculate(self.filters)
        self.assertEqual({c: lines[c]["vat_amount"] for c in ("18", "F19.1G3", "F19.1", "F20", "F20.1", "F20.2", "21",
                                                               "F20.3", "22")},
                         {"18": 1000.0, "F19.1G3": 600.0, "F19.1": 400.0, "F20": 600.0, "F20.1": 100.0,
                          "F20.2": 300.0, "21": 300.0, "F20.3": 200.0, "22": 600.0})
        self.assertEqual(vat_return._refund_check(lines)[0]["result"], vat_return.PASSED)
        fields = _xml_fields(lines)
        self.assertEqual({k: fields[k] for k in ("R190GB", "R191G3", "R191GB", "R200GB", "R201GB", "R202GB", "R2021GB",
                                                  "R203GB", "R210GB")},
                         {"R190GB": 1000.0, "R191G3": 600.0, "R191GB": 400.0, "R200GB": 600.0, "R201GB": 100.0,
                          "R202GB": 300.0, "R2021GB": 300.0, "R203GB": 200.0, "R210GB": 600.0})

    def test_a_refund_over_the_sum_of_art_200_1_3_is_an_error(self):
        _liability(self.org, _rate(20), "taxable_main", 1000, 200)
        _credit(self.org, 20, 6000, 1200)
        self._manual(**{"21": 300})
        lines = vat_return.calculate(self.filters)
        self.assertEqual((lines["F20"]["vat_amount"], lines["22"]["vat_amount"]), (0.0, 1000.0))
        self.assertEqual(vat_return._refund_check(lines)[0]["result"], vat_return.ERROR)


class TestVatReturnXml(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.tax_reporting import make_reporting_setting

        self.org = _vat_payer()
        make_reporting_setting(organization=self.org, tax_office_code="2657",
                               tax_office_name="ГУ ДПС У М.КИЄВІ, ПРАВОБЕРЕЖНА ДПІ")

    def _report(self, lines, report_type="original", appendix=(), status=None, organization=None):
        doc = frappe.get_doc({
            "doctype": "Regulated Report", "organization": organization or self.org, "report_kind": "vat_return",
            "periodicity": "month", "year": 2026, "period_number": 8, "period_from": "2026-08-01",
            "period_to": "2026-08-31", "report_type": report_type,
            "rows": [{"section": "declaration", "row_code": code, "row_title": code, "value": value}
                     for code, value in lines.items()],
            "appendix_rows": [{"appendix_code": "D1", "line_no": n, "data": json.dumps(row)}
                              for n, row in enumerate(appendix, 1)],
        })
        if status:
            doc.status = status
            doc.flags.ignore_permissions = True
            doc.flags.ignore_validate = True
            doc.flags.ignore_mandatory = True
            doc.insert()
            frappe.db.set_value("Regulated Report", doc.name, "status", status)
        return doc

    def _files(self, doc):
        with patch("beeone_app.tax_reporting.blanks.values._person", _person):
            return [(name, *xml_export.parse(data)) for name, data in xml_export.report_files(doc)]

    def test_every_field_of_the_map_is_an_element_of_the_declaration(self):
        from beeone_app.tax_reporting.xml_forms import vat_return as form

        for name, correcting in (("J0200126.xsd", False), ("F0200126.xsd", False), ("J0217026.xsd", True),
                                 ("F0217026.xsd", True)):
            known = {e.name for e in xml_export.schema(name).body}
            wanted = set(values.VAT_FIELDS)
            if correcting:
                wanted |= {f + suffix for f in values.VAT_FIELDS if f not in form.SINGLE_FIELDS for suffix in "46"}
            self.assertEqual(wanted - known, set(), name)

    def test_the_lines_of_the_form_lines_20_and_d3(self):
        from beeone_app.tests.factories.company import make_bank_account

        account = make_bank_account(owner=self.org)
        frappe.db.set_value("Organization", self.org, "main_bank_account", account.name)
        lines = {"1": 1000, "6.1": 200, "10.1": 350, "F4.1A": 750, "F4.1B": 150, "F10.1A": 6000, "F10.1B": 1200,
                 "F10.2A": 100, "F10.2B": 7, "F11.1A": 5000, "F11.1B": 1000, "F3A": 400, "F2.1A": 680, "F2.2A": 700,
                 "4": 300, "5": 50, "13": 2207, "16": 2207, "16.1": 2207, "18": 1857, "F19.1G3": 1500, "F19.1": 357,
                 "F20": 1500, "F20.1": 100, "F20.2": 300, "21": 300, "F20.3": 1100, "22": 1457}
        files = self._files(self._report(lines))
        self.assertEqual([f[1] for f in files], ["J0200126.xsd", "J0299826.xsd"])
        (_n, _x, head, body), (d3_name, _y, _h, d3) = files
        self.assertEqual([d["FILENAME"] for d in head["LINKED_DOCS"]["DOC"]], [d3_name])
        expected = {"R11GA": "1000", "R21GA": "680", "R22GA": "700", "R30GA": "400", "R41GA": "750", "R41GB": "150",
                    "R50GA": "350", "R51GA": "300", "R90GB": "350", "R101GA": "6000", "R101GB": "1200",
                    "R102GA": "100", "R102GB": "7", "R111GA": "5000", "R111GB": "1000", "R190GB": "1857",
                    "R191G3": "1500", "R191GB": "357", "R200GB": "1500", "R201GB": "100", "R202GB": "300",
                    "R2021GB": "300", "R203GB": "1100", "R210GB": "1457", "HD3": "1"}
        self.assertEqual({k: body.get(k) for k in expected}, expected)
        self.assertEqual((d3["R0303G2"], d3["R0303G3"], d3["R0304G2"], d3["R0305G1S"]),
                         ("8", "2026", "300", account.iban))

    def test_a_refund_against_other_payments_is_not_made(self):
        lines = {"18": 1000, "F19.1G3": 1000, "F20": 1000, "F20.2": 300, "F20.2.2": 300, "F20.3": 700, "22": 700}
        with self.assertRaises(xml_export.XmlExportError) as caught:
            self._files(self._report(lines))
        self.assertIn("20.2.2", str(caught.exception))

    def test_the_correcting_calculation_j0217026(self):
        filed = {"1": 1000, "6.1": 200, "10.1": 200, "F10.1A": 500, "F10.1B": 100, "13": 100, "16": 100,
                 "16.1": 100, "17": 100, "20": 100}
        self._report(filed, status="accepted")
        corrected = {**filed, "F10.1A": 750, "F10.1B": 150, "13": 150, "16": 150, "16.1": 150, "17": 50, "20": 50}
        doc = self._report(corrected, report_type="correcting")
        doc.filed_on = "2026-10-15"
        files = self._files(doc)
        self.assertEqual([f[1] for f in files], ["J0217026.xsd"])
        _name, _x, _head, body = files[0]
        self.assertEqual((body["HZY"], body["HZM"], body["HZYP"], body["HZMP"]), ("2026", "10", "2026", "8"))
        self.assertEqual((body["R101GA4"], body["R101GA"], body["R101GA6"]), ("500", "750", "250"))
        self.assertEqual((body["R101GB4"], body["R101GB"], body["R101GB6"]), ("100", "150", "50"))
        self.assertEqual((body["R180GB4"], body["R180GB"], body["R180GB6"]), ("100", "50", "-50"))
        self.assertEqual((body["R11GA4"], body["R11GA"]), ("1000", "1000"))
        self.assertNotIn("R11GA6", body)

    def test_a_correction_without_a_filed_declaration_is_refused(self):
        with self.assertRaises(xml_export.XmlExportError) as caught:
            self._files(self._report({"1": 1000}, report_type="correcting"))
        self.assertIn("Уточнюючий", str(caught.exception))

    def test_an_individual_entrepreneur_files_f0200126_and_f0217026(self):
        from beeone_app.tests.factories.tax_reporting import make_reporting_setting

        person = _vat_payer(legal_entity_kind="individual_entrepreneur")
        make_reporting_setting(organization=person, tax_office_code="2657", tax_office_name="ДПІ")
        rnokpp = frappe.db.get_value("Organization", person, "rnokpp")
        lines = {"1": 1000, "6.1": 200, "10.1": 200, "F10.1A": 500, "F10.1B": 100, "13": 100, "16": 100,
                 "16.1": 100, "17": 100, "20": 100}
        purchase = [{"section": "purchase", "tin": "436324109139", "invoice_number": "1", "invoice_date": "2026-08-03",
                     "base": 500, "vat": 100, "source_type": "VAT Credit"}]
        files = self._files(self._report(lines, appendix=purchase, organization=person))
        # the register of the forms of ДПС has no Д1 of F02: the package is the declaration alone
        self.assertEqual([f[1] for f in files], ["F0200126.xsd"])
        _name, _x, head, body = files[0]
        self.assertEqual((head["C_DOC"], body["HTIN"], body["R101GB"]), ("F02", rnokpp, "100"))
        self._report(lines, status="accepted", organization=person)
        doc = self._report({**lines, "F10.1B": 120, "17": 80, "20": 80}, report_type="correcting", organization=person)
        files = self._files(doc)
        self.assertEqual([f[1] for f in files], ["F0217026.xsd"])
        self.assertEqual(files[0][3]["R101GB6"], "20")


class TestCreditPeriod(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.org = _vat_payer()
        if not frappe.db.exists("Tax Parameter", {"parameter": "credit_period_days", "organization": ["is", "not set"]}):
            frappe.get_doc({"doctype": "Tax Parameter", "parameter": "credit_period_days", "value": 365,
                            "valid_from": "2020-01-01"}).insert(ignore_permissions=True)
        self.supplier = _counterparty()

    def _invoice(self, **values):
        from beeone_app.tests.factories.company import make_currency
        from beeone_app.tests.factories.vat import make_incoming_tax_invoice

        data = {"organization": self.org, "currency": make_currency("UAH").name, "counterparty": self.supplier, "supplier_invoice_date": "2026-01-10",
                "erpn_reg_date": "2026-01-15", "posting_date": "2026-01-15",
                "items": [{"item_description": "Товар", "vat_rate": _rate(20), "base": 1000, "vat_amount": 200}]}
        data.update(values)
        return make_incoming_tax_invoice(**data)

    def test_the_credit_goes_to_the_month_of_the_registration_by_default(self):
        doc = self._invoice()
        self.assertEqual(str(doc.credit_period), "2026-01-01")
        self.assertEqual(str(doc.credit_movements()[0]["tax_period"]), "2026-01-01")

    def test_the_365_days_run_from_the_date_of_the_tax_invoice(self):
        doc = self._invoice()
        # 2026-01-10 + 365 days, not the date of the registration (2026-01-15)
        self.assertEqual(str(doc.credit_deadline()), "2027-01-10")

    def test_a_later_period_within_the_term_takes_the_credit(self):
        doc = self._invoice(credit_period="2026-12-17")
        self.assertEqual(str(doc.credit_period), "2026-12-01")
        self.assertEqual(str(doc.tax_period_start()), "2026-12-01")
        self.assertEqual({str(r["tax_period"]) for r in doc.credit_movements()}, {"2026-12-01"})
        # the month of the 365th day is the last one
        self.assertEqual(str(self._invoice(credit_period="2027-01-01").credit_period), "2027-01-01")

    def test_a_period_after_the_term_or_before_the_registration_is_refused(self):
        with self.assertRaises(frappe.ValidationError):
            self._invoice(credit_period="2027-02-01")
        with self.assertRaises(frappe.ValidationError):
            self._invoice(credit_period="2025-12-01")
