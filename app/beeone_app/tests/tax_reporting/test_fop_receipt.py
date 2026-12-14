# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2894: the page «Податки» of mode «ФОП»: amounts with the explanation, the receipt with the NBU QR, the form of the
requisites of the Treasury, «Позначити сплаченим» (a posted Bank Payment tax_payment) and the access by roles."""

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.tax_reporting import fop_receipt, fop_taxes
from beeone_app.tax_reporting.page.fop_taxes import fop_taxes as page
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_bank_account, make_iban, make_organization
from beeone_app.tests.factories.tax_reporting import make_tax_book_entry, make_tax_parameter
from beeone_app.tests.reports.dataset import make_report_policy

VALUES = {"min_wage": 8647, "living_wage": 3328, "ssc_rate": 22, "military_levy_ep12_share": 10,
          "military_levy_ep3_rate": 1, "ep1_rate": 10, "ep2_rate": 20, "ep3_rate_no_vat": 5, "ep3_rate_vat": 3}
PERIOD = "2026-10-01"
ON = "2027-01-05"
TREASURY = make_iban("899998", 1234567)
RECIPIENT, CODE = "ГУ ДПС у Київській обл.", "44096797"


class TestFopReceipt(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.addCleanup(clear_settings_cache)
        for name, value in VALUES.items():
            if not frappe.db.exists("Tax Parameter", {"parameter": name, "valid_from": "2026-01-01",
                                                      "organization": ["is", "not set"]}):
                make_tax_parameter(parameter=name, value=value, valid_from="2026-01-01")
        self.org = make_organization(legal_entity_kind="individual_entrepreneur").name
        make_report_policy(organization=self.org, tax_system="simplified_3", vat_payer=0, ssc_self_payer=0,
                           single_tax_rate=5, comment="пільга")
        account = make_bank_account(owner=self.org).name
        frappe.db.set_value("Organization", self.org, "main_bank_account", account)
        make_tax_book_entry(organization=self.org, entry_date="2026-11-10", amount=148000)
        make_tax_book_entry(organization=self.org, entry_date="2026-12-10", amount=100000)
        frappe.db.set_single_value("BeeOne Settings", "default_organization", self.org)
        clear_settings_cache()

    def requisites(self, kind="single_tax", iban=TREASURY):
        return fop_receipt.save_requisites(self.org, kind, iban, RECIPIENT, CODE)

    def row(self, kind="single_tax"):
        (row,) = [r for r in fop_receipt.taxes(self.org, 2026, on=ON)["rows"]
                  if r["charge_kind"] == kind and r["period_label"] == "IV кв. 2026"]
        return row

    def test_table_amounts_and_explanation(self):
        row = self.row()
        self.assertEqual((12400, 0, 12400), (row["amount"], row["paid"], row["due"]))
        self.assertIn("248 000,00", row["explain"])
        self.assertIn(row["state"], ("due", "soon", "overdue"))

    def test_need_requisites_then_receipt(self):
        answer = fop_receipt.receipt(self.org, "single_tax", PERIOD)
        self.assertTrue(answer["need_requisites"])
        self.assertEqual("18050400 Єдиний податок", answer["title"])
        saved = self.requisites()
        self.assertEqual("18050400 Єдиний податок", saved["title"])
        data = fop_receipt.receipt(self.org, "single_tax", PERIOD)
        self.assertEqual((RECIPIENT, CODE, TREASURY, 12400), (data["recipient"], data["recipient_code"], data["iban"],
                                                              data["amount"]))
        self.assertTrue(data["purpose"].startswith("*;101;"))
        self.assertTrue(data["qr_svg"].startswith("data:image/"))

    def test_qr_text(self):
        self.requisites()
        data = fop_receipt.receipt(self.org, "single_tax", PERIOD)
        lines = data["qr_text"].split("\n")
        rnokpp = frappe.db.get_value("Organization", self.org, "rnokpp")
        self.assertEqual(12, len(lines))
        self.assertEqual(["BCD", "002", "1", "UCT", ""], lines[:5])
        self.assertEqual((TREASURY, "UAH12400.00", CODE), (lines[6], lines[7], lines[8]))
        self.assertTrue(lines[11].startswith(f"*;101;{rnokpp};"))

    def test_invalid_iban(self):
        for iban in (TREASURY[:-1] + str((int(TREASURY[-1]) + 1) % 10), make_iban("300001", 7654321), ""):
            with self.assertRaises(frappe.ValidationError):
                self.requisites(iban=iban)
        self.assertTrue(fop_receipt.receipt(self.org, "single_tax", PERIOD)["need_requisites"])

    def test_requisites_per_tax(self):
        self.requisites()
        # the only Treasury account stands for every tax (payment_assistant.tax_recipient) until a named one is added
        self.assertEqual(TREASURY, fop_receipt.receipt(self.org, "military_levy", PERIOD)["iban"])
        self.requisites("military_levy", make_iban("899998", 7654321))
        self.assertFalse((data := fop_receipt.receipt(self.org, "military_levy", PERIOD))["need_requisites"])
        self.assertEqual(2480, data["amount"])
        self.assertNotEqual(TREASURY, data["iban"])

    def test_mark_paid(self):
        self.requisites()
        result = fop_receipt.mark_paid(self.org, "single_tax", PERIOD)
        payment = frappe.get_doc("Bank Payment", result["payment"])
        self.assertEqual((1, "tax_payment"), (payment.docstatus, payment.operation_kind))
        self.assertEqual((payment.taxes[0].charge_kind, str(payment.taxes[0].tax_period), payment.taxes[0].amount),
                         ("single_tax", PERIOD, 12400))
        self.assertEqual(frappe.db.get_value("Organization", self.org, "main_bank_account"), payment.bank_account)
        self.assertEqual((12400, 0), (result["paid"], result["due"]))
        paid = frappe.get_all("Budget Settlement", filters={"organization": self.org, "charge_kind": "single_tax",
                                                           "tax_period": PERIOD}, pluck="paid")
        self.assertEqual([12400], paid)
        row = self.row()
        self.assertEqual((12400, 0, "сплачено"), (row["paid"], row["due"], row["state_label"]))
        with self.assertRaises(frappe.ValidationError):
            fop_receipt.mark_paid(self.org, "single_tax", PERIOD)

    def test_history_of_the_year(self):
        self.requisites()
        result = fop_receipt.mark_paid(self.org, "single_tax", PERIOD)
        year = frappe.db.get_value("Bank Payment", result["payment"], "posting_date").year
        (line,) = fop_receipt.history(self.org, year)
        self.assertEqual((result["payment"], "Єдиний податок", 12400), (line["payment"], line["label"], line["amount"]))
        self.assertEqual([], fop_receipt.history(self.org, year - 1))

    def test_roles(self):
        calls = [lambda: page.get_taxes(self.org, 2026), lambda: page.get_receipt("single_tax", PERIOD),
                 lambda: page.save_requisites("single_tax", TREASURY, RECIPIENT, CODE),
                 lambda: page.mark_paid("single_tax", PERIOD)]
        with self.as_user(["Менеджер з продажу"]):
            for call in calls:
                with self.assertRaises(frappe.PermissionError):
                    call()
        for role in fop_receipt.ROLES:
            with self.as_user([role]):
                fop_receipt.check_access()
                self.assertEqual(self.org, page.get_taxes(self.org, 2026)["organization"])
        roles = {r.role for r in frappe.get_doc("Page", "fop-taxes").roles}
        self.assertEqual(set(fop_receipt.ROLES), roles)
