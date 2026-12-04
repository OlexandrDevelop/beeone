# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2580 «Вивантаження в M.E.Doc» (docs/звітність/вивантаження-medoc.md, tax_reporting/medoc_export.py).

A posted tax invoice (J1201016), an adjustment (J1201216) and a VAT return (J0200126) of one organization: the button
of a form gives the file of the document with the standard name of ДПС after the XSD check and marks it; the page
lists the documents of the period with their state (ok / the error / exported before); the package is one zip with
the folders «Податкові накладні/», «Розрахунки коригування/», «Звітність/<код форми>/», a document with an error is
not packed but listed; «Лише нові» leaves out the exported ones. The files are validated here again by lxml.
"""

import base64
import io
import secrets
import zipfile
from pathlib import Path
from unittest.mock import patch

import frappe
from lxml import etree

from beeone_app.tax_reporting import medoc_export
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
from beeone_app.tests.factories.sales import make_sales_shipment
from beeone_app.tests.factories.tax_reporting import make_reporting_setting
from beeone_app.tests.factories.vat import _tax_invoice_row, make_tax_invoice

OFFICE = "2650"
APP = Path(medoc_export.__file__).resolve().parents[1]
LINES = {"1": 4254108.92, "6.1": 850821.79, "10.1": 850822, "13": 893890.77, "16": 893890.77, "19": 79567,
         "16.1": 973458, "18": 122636, "22": 122636}


def _person(organization, kind):
    return ("ВЛАДИСЛАВ ЧОРНОБАЙ", "3474613973") if kind == "head" else ("", "")


def _valid(data, xsd_name):
    folder = "vat/integrations/xsd" if xsd_name.startswith(("J12", "F12")) else "tax_reporting/xsd"
    schema = etree.XMLSchema(etree.parse(str(APP / folder / xsd_name)))
    root = etree.fromstring(data)
    return schema.validate(root) and data.decode("cp1251") is not None


class TestMedocExport(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.patches = [patch("beeone_app.tax_reporting.blanks.values._person", _person)]
        for item in self.patches:
            item.start()
        self.ipn = "4" + "".join(secrets.choice("0123456789") for _ in range(11))
        self.org = make_organization(vat_number=self.ipn)
        make_accounting_policy(organization=self.org.name, vat_payer=1, vat_return_periodicity="month")
        make_reporting_setting(organization=self.org.name, tax_office_code=OFFICE,
                               tax_office_name="ГУ ДПС У М.КИЄВІ, ПРАВОБЕРЕЖНА ДПІ")
        person = make_individual(first_name="Олена", last_name="Коваль", tax_id=make_tax_id(), documents=[])
        employee = make_employee(organization=self.org.name, individual=person.name)
        make_responsible_person(organization=self.org.name, responsible_kind="head",
                                employee=employee.name, valid_from="2026-01-01")
        unit = frappe.db.get_value("UOM", {"code": "796"}, "name") or make_uom(code="796", symbol="шт").name
        self.rate = make_vat_rate().name
        buyer_ipn = "3" + "".join(secrets.choice("0123456789") for _ in range(11))
        counterparty = make_counterparty(edrpou=make_edrpou(secrets.randbelow(3_000_000)), itn=buyer_ipn).name
        # the contract is in the accounting currency (the multi-currency accounting is off)
        currency = make_currency("UAH").name
        from beeone_app.company.settings import clear_settings_cache

        # set as values, not saved: the settings of a fresh test site miss other required constants
        for field, value in {"accounting_currency": currency, "default_organization": self.org.name,
                             "use_fixed_assets": 1, "accounting_start_date": "2026-01-01"}.items():
            frappe.db.set_single_value("BeeOne Settings", field, value)
        clear_settings_cache()
        contract = make_counterparty_contract(organization=self.org.name, counterparty=counterparty,
                                              settlement_currency=currency).name
        shipment = make_sales_shipment(organization=self.org.name, counterparty=counterparty, contract=contract,
                                       currency=currency, posting_date=frappe.utils.today()).name
        self.invoice = make_tax_invoice(
            organization=self.org.name, currency=currency, vat_rate=self.rate, invoice_number="17/1",
            counterparty=counterparty, contract=contract, buyer_tin=buyer_ipn, base_document=shipment,
            items=[{**_tax_invoice_row(self.rate, shipment), "uom": unit}],
        )
        self._post("Tax Invoice", self.invoice.name)
        # a summary invoice with a reason that has no code of ДПС: the generator refuses it
        self.broken = make_tax_invoice(summary=True, organization=self.org.name, vat_rate=self.rate,
                                       invoice_number="19/1")
        self._post("Tax Invoice", self.broken.name)
        frappe.db.set_value("Tax Invoice", self.invoice.name, "erpn_status", "registered", update_modified=False)
        self.adjustment = frappe.get_doc({
            "doctype": "Tax Invoice Adjustment", "posting_date": self.invoice.invoice_date,
            "operation_kind": "decrease", "organization": self.org.name, "counterparty": counterparty,
            "contract": contract, "tax_invoice": self.invoice.name, "adjustment_date": self.invoice.invoice_date,
            "adjustment_reason": "other", "comment": "знижка", "adjustment_number": "3/1",
            "erpn_status": "not_registered", "currency": currency, "exchange_rate": 1,
            "items": [{"invoice_row": 1, "item_description": "Товар для ПН", "uktzed_code": "8471",
                       "qty_before": 1, "qty_after": 1, "price_before": 100, "price_after": 90,
                       "vat_rate": self.rate, "delta_base": -10, "delta_vat": -2}],
        }).insert(ignore_permissions=True)
        self._post("Tax Invoice Adjustment", self.adjustment.name)
        self.today = frappe.utils.getdate(self.invoice.invoice_date)
        self.date_from = self.today.replace(day=1)
        self.date_to = frappe.utils.get_last_day(self.today)
        self.report = self._report("checked")

    def tearDown(self):
        for item in self.patches:
            item.stop()
        super().tearDown()

    def _post(self, doctype, name):
        frappe.db.set_value(doctype, name, "docstatus", 1, update_modified=False)

    def _report(self, status):
        doc = frappe.get_doc({
            "doctype": "Regulated Report", "organization": self.org.name, "report_kind": "vat_return",
            "periodicity": "month", "year": self.today.year, "period_number": self.today.month,
            "period_from": self.date_from, "period_to": self.date_to, "report_type": "original",
            "posting_date": self.date_to,
            "rows": [{"row_code": code, "value": value, "section": "1", "row_title": code} for code, value in LINES.items()],
        })
        doc.flags.ignore_validate = True
        doc.flags.ignore_mandatory = True
        doc.insert(ignore_permissions=True)
        frappe.db.set_value("Regulated Report", doc.name, "status", status, update_modified=False)
        return doc

    def _preview(self, groups=medoc_export.GROUPS, ready_only=1):
        rows = medoc_export.preview(self.org.name, str(self.date_from), str(self.date_to), list(groups), ready_only)
        return {(r["doctype"], r["name"]): r for r in rows["rows"]}

    def _marks(self, doctype, name):
        return frappe.get_all(medoc_export.LOG, filters={"reference_doctype": doctype, "reference_name": name},
                              fields=["exported_by", "mode", "file_name", "exported_at"])

    # ------------------------------------------------------------ AC3: the button of a form

    def test_the_button_gives_the_xml_of_the_document_with_the_standard_name_and_marks_it(self):
        out = medoc_export.export_document("Tax Invoice", self.invoice.name)
        name = (f"{OFFICE}{self.org.edrpou.zfill(10)}J1201016100{17:07d}1"
                f"{self.today.month:02d}{self.today.year}{OFFICE}.xml")
        self.assertEqual(out["file_name"], name)
        self.assertTrue(_valid(base64.b64decode(out["content"]), "J1201016.xsd"))
        marks = self._marks("Tax Invoice", self.invoice.name)
        self.assertEqual([(m.exported_by, m.mode, m.file_name) for m in marks], [(frappe.session.user, "document", name)])
        self.assertEqual(medoc_export.last_export("Tax Invoice", self.invoice.name)["exported_by"], frappe.session.user)

        out = medoc_export.export_document("Tax Invoice Adjustment", self.adjustment.name)
        self.assertIn("J1201216", out["file_name"])
        self.assertTrue(_valid(base64.b64decode(out["content"]), "J1201216.xsd"))

        out = medoc_export.export_document("Regulated Report", self.report.name)
        self.assertIn("J0200126", out["file_name"])
        self.assertTrue(_valid(base64.b64decode(out["content"]), "J0200126.xsd"))
        # a repeated export is allowed and adds a mark
        medoc_export.export_document("Tax Invoice", self.invoice.name)
        self.assertEqual(len(self._marks("Tax Invoice", self.invoice.name)), 2)

    def test_an_error_of_the_xml_is_shown_and_no_file_is_given_nor_marked(self):
        with self.assertRaises(frappe.ValidationError) as caught:
            medoc_export.export_document("Tax Invoice", self.broken.name)
        self.assertTrue(str(caught.exception))
        self.assertEqual(self._marks("Tax Invoice", self.broken.name), [])
        with self.assertRaises(frappe.ValidationError):
            medoc_export.export_document("Sales Shipment", self.invoice.base_document)

    def test_a_file_not_valid_by_its_xsd_is_refused_by_the_check(self):
        from beeone_app.vat.integrations import erpn

        name, data = erpn.invoice_xml(self.invoice.name)
        self.assertEqual(medoc_export.check_xsd(name, data), "J1201016.xsd")
        broken = data.replace(b"<HNUM>17</HNUM>", b"<HNUM>X</HNUM>")
        self.assertNotEqual(broken, data)
        with self.assertRaises(medoc_export.MedocExportError) as caught:
            medoc_export.check_xsd(name, broken)
        self.assertIn("J1201016.xsd", str(caught.exception))

    # ------------------------------------------------------------ AC1: the page

    def test_the_page_lists_the_documents_of_the_period_with_their_state(self):
        rows = self._preview()
        invoice = rows[("Tax Invoice", self.invoice.name)]
        self.assertEqual((invoice["state"], invoice["type"], invoice["number"]), ("ok", "Податкова накладна", "17/1"))
        self.assertEqual(invoice["folder"], "Податкові накладні")
        self.assertEqual(invoice["amount"], 120)
        broken = rows[("Tax Invoice", self.broken.name)]
        self.assertEqual(broken["state"], "error")
        self.assertTrue(broken["error"])
        adjustment = rows[("Tax Invoice Adjustment", self.adjustment.name)]
        self.assertEqual((adjustment["state"], adjustment["amount"]), ("ok", -12))
        report = rows[("Regulated Report", self.report.name)]
        self.assertEqual((report["state"], report["folder"]), ("ok", "Звітність/J0200126"))
        self.assertIn(frappe.utils.formatdate(self.date_to), report["party"])
        # the groups: only the reports
        self.assertEqual({d for d, _n in self._preview(["reports"])}, {"Regulated Report"})
        # a draft report is listed only when all the reports are asked for
        draft = self._report("draft")
        self.assertNotIn(("Regulated Report", draft.name), self._preview())
        self.assertIn(("Regulated Report", draft.name), self._preview(ready_only=0))
        # the period: nothing of the organization in the next month
        later = frappe.utils.add_months(self.date_from, 1)
        self.assertEqual(medoc_export.preview(self.org.name, str(later), str(frappe.utils.get_last_day(later)))["rows"], [])
        # an exported document is marked so
        medoc_export.export_document("Tax Invoice", self.invoice.name)
        invoice = self._preview()[("Tax Invoice", self.invoice.name)]
        self.assertEqual((invoice["state"], invoice["exported_by"]), ("exported", frappe.session.user))
        self.assertTrue(invoice["exported_at"])

    def test_the_organization_of_the_page_is_the_last_chosen_one(self):
        self._preview()
        self.assertEqual(medoc_export.defaults()["organization"], self.org.name)

    def test_the_reports_of_the_state_statistics_have_their_own_group(self):
        kinds = medoc_export.xml_kinds()
        self.assertIn("vat_return", kinds)
        statistics = {k for k in kinds if frappe.db.get_value("Report Kind", k, "recipient") == "Держстат"}
        self.assertTrue(statistics)
        self.assertFalse(statistics & {"vat_return", "profit_return"})

    # ------------------------------------------------------------ AC2, AC4: the package

    def test_the_package_is_one_zip_by_folders_without_the_documents_with_an_error(self):
        items = [{"doctype": d, "name": n} for d, n in self._preview()]
        out = medoc_export.export(items)
        self.assertEqual(out["documents"], 3)
        self.assertEqual([e["name"] for e in out["errors"]], [self.broken.name])
        self.assertTrue(out["errors"][0]["error"])
        self.assertIn("19/1", out["errors"][0]["title"])
        archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(out["content"])))
        names = archive.namelist()
        self.assertEqual(out["files"], len(names))
        folders = {n.rsplit("/", 1)[0] for n in names}
        self.assertEqual(folders, {"Податкові накладні", "Розрахунки коригування", "Звітність/J0200126"})
        for path in names:
            folder, file_name = path.rsplit("/", 1)
            data = archive.read(path)
            xsd_name = etree.fromstring(data).get("{http://www.w3.org/2001/XMLSchema-instance}noNamespaceSchemaLocation")
            self.assertTrue(_valid(data, xsd_name), path)
            self.assertTrue(file_name.startswith(OFFICE + self.org.edrpou.zfill(10)), path)
            self.assertTrue(file_name.endswith(OFFICE + ".xml"), path)
        self.assertTrue(any("J1201016" in n for n in names if n.startswith("Податкові накладні/")))
        self.assertTrue(any("J1201216" in n for n in names if n.startswith("Розрахунки коригування/")))
        # every packed document is marked, the one with an error is not
        for doctype, name in (("Tax Invoice", self.invoice.name), ("Tax Invoice Adjustment", self.adjustment.name),
                              ("Regulated Report", self.report.name)):
            self.assertEqual([m.mode for m in self._marks(doctype, name)], ["package"])
        self.assertEqual(self._marks("Tax Invoice", self.broken.name), [])

    def test_only_new_leaves_out_the_exported_documents(self):
        medoc_export.export_document("Tax Invoice", self.invoice.name)
        items = [{"doctype": "Tax Invoice", "name": self.invoice.name},
                 {"doctype": "Tax Invoice Adjustment", "name": self.adjustment.name}]
        out = medoc_export.export(items, only_new=1)
        self.assertEqual(out["skipped"], [{"doctype": "Tax Invoice", "name": self.invoice.name}])
        names = zipfile.ZipFile(io.BytesIO(base64.b64decode(out["content"]))).namelist()
        self.assertEqual([n.rsplit("/", 1)[0] for n in names], ["Розрахунки коригування"])
        # everything exported: nothing to give
        out = medoc_export.export(items, only_new=1)
        self.assertEqual((out["documents"], out["content"], len(out["skipped"])), (0, None, 2))

    # ------------------------------------------------------------ AC3, AC5: the commands of the forms and the lists

    def test_the_commands_are_wired_in_the_forms_the_lists_and_the_menu(self):
        from beeone_app import hooks
        from beeone_app.core import desk

        self.assertIn("/assets/beeone_app/js/beeone_medoc.js", hooks.app_include_js)
        script = (APP / "public" / "js" / "beeone_medoc.js").read_text()
        for doctype in medoc_export.DOCTYPES:
            self.assertIn(f'"{doctype}"', script)
        self.assertIn("add_actions_menu_item", script)
        self.assertIn("export_document", script)
        self.assertIn("Вивантажити в M.E.Doc", script)
        self.assertIn('"medoc-export"', Path(desk.__file__).read_text())
        self.assertTrue(frappe.db.exists("Page", "medoc-export"))
        self.assertTrue(frappe.db.exists("DocType", medoc_export.LOG))
