# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The XML of a tax invoice (J1201016) and of an adjustment calculation (J1201216) for ЄРПН.

Source of truth: docs/пдв/податкова-накладна.md, docs/пдв/розрахунок-коригування.md («XML для ЄРПН»),
docs/звітність/xml-формати.md; the official XSD are in beeone_app/vat/integrations/xsd (README.md: the sources).
The files are validated here against the XSD independently of the module (lxml), then the key elements are read.
"""

import secrets
from pathlib import Path

import frappe
from lxml import etree

from beeone_app.tax_reporting.integrations import tax_xml
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import (
    make_accounting_policy,
    make_currency,
    make_edrpou,
    make_organization,
    make_responsible_person,
)
from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
from beeone_app.tests.factories.payroll import make_employee, make_individual, make_tax_id
from beeone_app.tests.factories.products import make_uom, make_vat_rate
from beeone_app.tests.factories.tax_reporting import make_reporting_setting
from beeone_app.tests.factories.sales import make_sales_shipment
from beeone_app.tests.factories.vat import _tax_invoice_row, make_tax_invoice
from beeone_app.vat.integrations import erpn

XSD = Path(erpn.__file__).resolve().parent / "xsd"
OFFICE = "2650"


def _schema(name):
    return etree.XMLSchema(etree.parse(str(XSD / name)))


def _unit():
    """«шт» of the initial set: its code 796 is written as 2009 of ДК 011-96."""
    name = frappe.db.get_value("UOM", {"code": "796"}, "name")
    return name or make_uom(code="796", symbol="шт").name


class TestErpnXml(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.ipn = "4" + "".join(secrets.choice("0123456789") for _ in range(11))
        self.org = make_organization(vat_number=self.ipn)
        make_accounting_policy(organization=self.org.name, vat_payer=1, vat_return_periodicity="month")
        make_reporting_setting(organization=self.org.name, tax_office_code=OFFICE)
        self.rnokpp = make_tax_id()
        person = make_individual(first_name="Олена", last_name="Коваль", tax_id=self.rnokpp, documents=[])
        employee = make_employee(organization=self.org.name, individual=person.name)
        make_responsible_person(organization=self.org.name, responsible_kind="head",
                                employee=employee.name, valid_from="2026-01-01")
        self.unit = _unit()
        self.rate = make_vat_rate().name
        self.buyer_code = make_edrpou(secrets.randbelow(3_000_000))
        buyer_ipn = "3" + "".join(secrets.choice("0123456789") for _ in range(11))
        counterparty = make_counterparty(edrpou=self.buyer_code, itn=buyer_ipn).name
        currency = make_currency("UAH").name
        contract = make_counterparty_contract(organization=self.org.name, counterparty=counterparty,
                                              settlement_currency=currency).name
        shipment = make_sales_shipment(organization=self.org.name, counterparty=counterparty, contract=contract,
                                       currency=currency, posting_date=frappe.utils.today()).name
        self.invoice = make_tax_invoice(
            organization=self.org.name, currency=currency, vat_rate=self.rate, invoice_number="17/1",
            counterparty=counterparty, contract=contract, buyer_tin=buyer_ipn, base_document=shipment,
            items=[{**_tax_invoice_row(self.rate, shipment), "uom": self.unit}],
        )
        frappe.db.set_value("Tax Invoice", self.invoice.name, "docstatus", 1, update_modified=False)

    def _adjustment(self, rows, **values):
        frappe.db.set_value("Tax Invoice", self.invoice.name, "erpn_status", "registered", update_modified=False)
        doc = frappe.get_doc({
            "doctype": "Tax Invoice Adjustment", "posting_date": self.invoice.invoice_date,
            "operation_kind": "decrease", "organization": self.org.name, "counterparty": self.invoice.counterparty,
            "contract": self.invoice.contract, "tax_invoice": self.invoice.name,
            "adjustment_date": self.invoice.invoice_date, "adjustment_reason": "other", "comment": "знижка",
            "adjustment_number": "3/1", "erpn_status": "not_registered", "currency": self.invoice.currency,
            "exchange_rate": 1, "items": rows, **values,
        })
        doc.insert(ignore_permissions=True)
        frappe.db.set_value("Tax Invoice Adjustment", doc.name, "docstatus", 1, update_modified=False)
        return doc

    def _check(self, data, xsd_name):
        """The file is windows-1251 and valid against the official XSD; returns the root."""
        self.assertTrue(data.startswith(b"<?xml version='1.0' encoding='windows-1251'?>")
                        or data.startswith(b'<?xml version="1.0" encoding="windows-1251"?>'))
        data.decode("cp1251")
        root = etree.fromstring(data)
        schema = _schema(xsd_name)
        self.assertTrue(schema.validate(root), schema.error_log)
        return root

    def _file_name(self, sub, number):
        today = frappe.utils.getdate(self.invoice.invoice_date)
        return (f"{OFFICE}{self.org.edrpou.zfill(10)}J12{sub}161{0:02d}{number:07d}1"
                f"{today.month:02d}{today.year}{OFFICE}.xml")

    def test_the_invoice_is_a_valid_j1201016(self):
        name, data = erpn.invoice_xml(self.invoice.name)
        root = self._check(data, "J1201016.xsd")
        self.assertEqual(name, self._file_name("010", 17))
        head, body = root.find("DECLARHEAD"), root.find("DECLARBODY")
        self.assertEqual([head.findtext(t) for t in ("TIN", "C_DOC", "C_DOC_SUB", "C_DOC_VER", "C_STI_ORIG")],
                         [self.org.edrpou, "J12", "010", "16", OFFICE])
        self.assertEqual((head.findtext("C_REG"), head.findtext("C_RAJ")), ("26", "50"))
        self.assertEqual(body.findtext("HNUM"), "17")
        self.assertEqual(body.findtext("HFILL"), tax_xml.format_date(self.invoice.invoice_date))
        self.assertEqual(body.findtext("HKSEL"), self.ipn)
        self.assertEqual((body.findtext("HTINSEL"), body.findtext("HKS")), (self.org.edrpou, "1"))
        self.assertEqual(body.findtext("HNAMESEL"), self.org.full_name)
        self.assertEqual(body.findtext("HKBUY"), self.invoice.buyer_tin)
        self.assertEqual(body.findtext("HNAMEBUY"), self.invoice.buyer_name)
        self.assertEqual((body.findtext("HTINBUY"), body.findtext("HKB")), (self.buyer_code, "1"))
        self.assertIsNone(body.find("HTYPR"))
        totals = {t: body.findtext(t) for t in ("R04G11", "R03G11", "R03G7", "R01G7")}
        self.assertEqual(totals, {"R04G11": "120.00", "R03G11": "20.00", "R03G7": "20.00", "R01G7": "100.00"})
        row = {el.tag[5:]: el.text for el in body if el.tag.startswith("RXXXX") and el.get("ROWNUM") == "1"}
        self.assertEqual(row, {"G3S": "Товар для ПН", "G4": "8471", "G4S": frappe.db.get_value("UOM", self.unit, "symbol"),
                               "G105_2S": "2009", "G5": "1", "G6": "100", "G008": "20", "G010": "100.00",
                               "G11_10": "20.00"})
        self.assertEqual((body.findtext("HBOS"), body.findtext("HKBOS")), ("Олена КОВАЛЬ", self.rnokpp))

    def test_a_summary_invoice_to_non_payers_has_the_reason_and_the_conventional_buyer(self):
        summary = make_tax_invoice(summary=True, organization=self.org.name, vat_rate=self.rate,
                                   invoice_number="18/1", no_invoice_reason="buyer_not_payer")
        frappe.db.set_value("Tax Invoice", summary.name, "docstatus", 1, update_modified=False)
        _, data = erpn.invoice_xml(summary.name)
        body = self._check(data, "J1201016.xsd").find("DECLARBODY")
        self.assertEqual((body.findtext("HORIG1"), body.findtext("HTYPR")), ("1", "02"))
        self.assertEqual((body.findtext("HKBUY"), body.findtext("HNAMEBUY")), ("100000000000", "Неплатник"))
        self.assertIsNone(body.find("HTINBUY"))

    def test_a_reason_without_a_dps_code_blocks_the_export(self):
        summary = make_tax_invoice(summary=True, organization=self.org.name, vat_rate=self.rate, invoice_number="19/1")
        frappe.db.set_value("Tax Invoice", summary.name, "docstatus", 1, update_modified=False)
        with self.assertRaises(tax_xml.TaxXmlError):
            erpn.invoice_xml(summary.name)

    def test_the_export_needs_a_posted_document_and_the_tax_office(self):
        frappe.db.set_value("Tax Invoice", self.invoice.name, "docstatus", 0, update_modified=False)
        with self.assertRaises(tax_xml.TaxXmlError):
            erpn.invoice_xml(self.invoice.name)
        frappe.db.set_value("Tax Invoice", self.invoice.name, "docstatus", 1, update_modified=False)
        frappe.db.set_value("Reporting Setting", {"organization": self.org.name}, "tax_office_code", "")
        with self.assertRaises(tax_xml.TaxXmlError):
            erpn.invoice_xml(self.invoice.name)

    def test_a_price_decrease_is_a_valid_j1201216_registered_by_the_buyer(self):
        doc = self._adjustment([{"invoice_row": 1, "item_description": "Товар для ПН", "uktzed_code": "8471",
                                 "qty_before": 1, "qty_after": 1, "price_before": 100, "price_after": 90,
                                 "vat_rate": self.rate, "delta_base": -10, "delta_vat": -2}])
        name, data = erpn.adjustment_xml(doc.name)
        root = self._check(data, "J1201216.xsd")
        self.assertEqual(name, self._file_name("012", 3))
        head, body = root.find("DECLARHEAD"), root.find("DECLARBODY")
        self.assertEqual((head.findtext("C_DOC_SUB"), head.findtext("C_DOC_VER")), ("012", "16"))
        self.assertEqual((body.findtext("HERPN"), body.find("HERPN0")), ("1", None))
        self.assertEqual((body.findtext("HNUM"), body.findtext("HPODNUM")), ("3", "17"))
        self.assertEqual(body.findtext("HPODFILL"), tax_xml.format_date(self.invoice.invoice_date))
        self.assertEqual((body.findtext("HKSEL"), body.findtext("HKBUY")), (self.ipn, self.invoice.buyer_tin))
        self.assertEqual({t: body.findtext(t) for t in ("R001G03", "R02G9", "R01G9")},
                         {"R001G03": "-2.00", "R02G9": "-2.00", "R01G9": "-10.00"})
        row = {el.tag[5:]: el.text for el in body if el.tag.startswith("RXXXX") and el.get("ROWNUM") == "1"}
        self.assertEqual({k: row.get(k) for k in ("G001", "G21", "G22", "G7", "G8", "G5", "G008", "G010", "G11_10")},
                         {"G001": "1", "G21": "101", "G22": "1", "G7": "-10", "G8": "1", "G5": None, "G008": "20",
                          "G010": "-10.00", "G11_10": "-2.00"})
        self.assertEqual(row["G105_2S"], "2009")

    def test_a_return_clears_the_row_and_an_increase_is_registered_by_the_seller(self):
        doc = self._adjustment([{"invoice_row": 1, "item_description": "Товар для ПН", "uktzed_code": "8471",
                                 "qty_before": 1, "qty_after": 0, "price_before": 100, "price_after": 100,
                                 "vat_rate": self.rate, "delta_base": -100, "delta_vat": -20}])
        body = self._check(erpn.adjustment_xml(doc.name)[1], "J1201216.xsd").find("DECLARBODY")
        row = {el.tag[5:]: el.text for el in body if el.tag.startswith("RXXXX")}
        self.assertEqual((row["G21"], row["G5"], row["G6"], row.get("G7")), ("103", "-1", "100", None))

        frappe.db.set_value("Tax Invoice Adjustment", doc.name, "docstatus", 0, update_modified=False)
        frappe.db.delete("Tax Invoice Adjustment", doc.name)
        up = self._adjustment([{"invoice_row": 1, "item_description": "Товар для ПН", "uktzed_code": "8471",
                                "qty_before": 1, "qty_after": 2, "price_before": 100, "price_after": 100,
                                "vat_rate": self.rate, "delta_base": 100, "delta_vat": 20}],
                              operation_kind="increase", adjustment_number="4/1")
        body = self._check(erpn.adjustment_xml(up.name)[1], "J1201216.xsd").find("DECLARBODY")
        self.assertEqual((body.findtext("HERPN0"), body.find("HERPN")), ("1", None))
        self.assertEqual(body.findtext("R001G03"), "20.00")

    def test_a_row_changing_both_the_quantity_and_the_price_is_refused(self):
        doc = self._adjustment([{"invoice_row": 1, "item_description": "Товар для ПН", "qty_before": 2,
                                 "qty_after": 1, "price_before": 100, "price_after": 90, "vat_rate": self.rate,
                                 "delta_base": -110, "delta_vat": -22}])
        with self.assertRaises(tax_xml.TaxXmlError):
            erpn.adjustment_xml(doc.name)

    def test_the_registry_holds_the_current_releases(self):
        from beeone_app.vat.integrations import erpn_body

        for c_doc in ("J12", "F12"):
            for sub in ("010", "012"):
                profile = erpn_body.REGISTRY.resolve(c_doc, sub, "16", "2026-11-26")
                self.assertTrue((XSD / profile.xsd_name).is_file())
                _schema(profile.xsd_name)
