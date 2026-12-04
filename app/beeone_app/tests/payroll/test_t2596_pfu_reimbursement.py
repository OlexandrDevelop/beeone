# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2596: the reimbursement of the Pension Fund for the sick leaves — Bank Receipt «Відшкодування від ПФУ» (НР-9 Дт 311
Кт 377) marks the claim paid, the PFU payment of a bank statement is recognized, the report «Розрахунки з ПФУ за
лікарняними» shows the debt of the fund equal to the balance of 377.

Source of truth: docs/гроші/надходження-на-рахунок.md (kind «Відшкодування від ПФУ», `sick_leave`, А7),
docs/гроші/обмін-з-банком.md (step 3.4), docs/зарплата/звіт-розрахунки-з-пфу.md, docs/бухоблік/проводки-документів.md
(НР-9, ЗП-1). Real PostgreSQL documents: posting, cancelling, the ledger, the recognition and the report.
"""

from decimal import Decimal

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.tests.base import HiveFirmTestCase

REPORT = "beeone_app.payroll.report.pfu_sick_leave_settlements.pfu_sick_leave_settlements"
CERTIFICATE = "2596001-12345678-1"


class TestPfuReimbursement(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.ledger.resolver import clear_account_cache
        from beeone_app.payroll.setup.earning_kinds import ensure_predefined_kinds
        from beeone_app.tests.factories.company import make_bank_account, make_business_unit, make_currency, make_organization
        from beeone_app.tests.factories.counterparties import make_counterparty
        from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item
        from beeone_app.tests.factories.ledger import make_ledger_policy
        from beeone_app.tests.factories.money import make_cash_flow_item
        from beeone_app.tests.factories.payroll import make_employee, make_employee_history

        clear_account_cache()
        ensure_predefined_kinds()
        self.addCleanup(clear_settings_cache)
        self.currency = make_currency("UAH").name
        self.org = make_organization().name
        make_ledger_policy(organization=self.org, period="2026-01-01")
        for key, value in {
            "accounting_start_date": "2026-01-01",
            "use_payroll": 1,
            "accounting_currency": self.currency,
            "default_organization": self.org,
            "default_business_line": make_business_line().name,
        }.items():
            frappe.db.set_single_value("BeeOne Settings", key, value)
        clear_settings_cache()
        self.employee = make_employee(organization=self.org, hire_date="2026-01-01").name
        self.department = make_business_unit(unit_type="department").name
        make_employee_history(employee=self.employee, period="2026-01-01", is_working=1, employment_type="main",
                              department=self.department)
        self.item = make_income_expense_item().name
        self.pfu = make_counterparty(counterparty_name="Головне управління Пенсійного фонду України в м. Києві").name
        frappe.db.set_value("Organization", self.org, "pfu_counterparty", self.pfu)
        self.bank = make_bank_account(owner=self.org, currency=self.currency).name
        self.flow = make_cash_flow_item(direction="receipt").name

    # ------------------------------------------------------------ the records

    def sick_leave(self, certificate=CERTIFICATE, organization=None, employee=None):
        doc = frappe.get_doc({
            "doctype": "Sick Leave",
            "organization": organization or self.org,
            "employee": employee or self.employee,
            "posting_date": "2026-03-11",
            "sick_kind": "illness",
            "insurance_years": 10,
            "insurance_manual": 1,
            "recent_insurance_months": 12,
            "recent_service_confirmed": 1,
            "certificate_number": certificate,
            "date_from": "2026-03-02",
            "date_to": "2026-03-11",
            # 15 500 + 14 000 for 31 + 28 days → 500.00 a day; 5 days of the fund → 2 500.00
            "earnings": [
                {"month": "2026-01-01", "earnings": 15500, "days": 31, "is_manual": 1},
                {"month": "2026-02-01", "earnings": 14000, "days": 28, "is_manual": 1},
            ],
        })
        doc.insert(ignore_permissions=True)
        doc.submit()
        frappe.db.set_value("Sick Leave", doc.name, {"pfu_status": "filed", "pfu_filed_on": "2026-03-13"})
        return doc

    def receipt(self, amount, sick_leave=None, posting_date="2026-03-25", submit=True, **values):
        data = {
            "doctype": "Bank Receipt",
            "posting_date": posting_date,
            "posting_time": "10:00:00",
            "operation_kind": "pfu_reimbursement",
            "organization": self.org,
            "bank_account": self.bank,
            "currency": self.currency,
            "exchange_rate": 1,
            "exchange_multiplicity": 1,
            "counterparty": self.pfu,
            "sick_leave": sick_leave,
            "cash_flow_item": self.flow,
            "document_amount": amount,
            "reflect_in_ledger": 1,
        }
        data.update(values)
        doc = frappe.get_doc(data).insert(ignore_permissions=True)
        if submit:
            doc.submit()
        return doc

    def accrual(self, amount, period="2026-03-01"):
        from beeone_app.payroll.accrual_calc import recalc_deductions

        doc = frappe.get_doc({
            "doctype": "Payroll Accrual",
            "organization": self.org,
            "reflect_in_ledger": 1,
            "pay_period": period,
            "posting_date": str(frappe.utils.get_last_day(period)),
            "accruals": [{
                "employee": self.employee, "earning_kind": "sick_pay_fund", "amount": amount,
                "department": self.department, "income_expense_item": self.item,
                "business_line": frappe.db.get_single_value("BeeOne Settings", "default_business_line"),
            }],
        })
        recalc_deductions(doc)
        doc.insert(ignore_permissions=True)
        doc.submit()
        return doc

    def claim(self, name):
        return frappe.db.get_value("Sick Leave", name, ["pfu_status", "pfu_paid_on"], as_dict=True)

    def entries(self, registrar, account=None):
        rows = frappe.get_all("Ledger Entry", filters={"registrar": registrar},
                              fields=["account_dr", "account_cr", "subconto_dr_1", "subconto_cr_1", "amount"])
        return [(r.account_dr, r.account_cr, r.subconto_dr_1, r.subconto_cr_1, Decimal(str(r.amount)))
                for r in rows if account in (None, r.account_dr, r.account_cr)]

    # ------------------------------------------------------------ AC1: Дт 311 Кт 377, the claim is paid

    def test_receipt_posts_311_377_and_marks_the_claim_paid(self):
        claim = self.sick_leave()
        self.assertEqual(claim.fund_amount, 2500)
        doc = self.receipt(2500, claim.name)
        entries = self.entries(doc.name)
        self.assertEqual(len(entries), 1)
        dr, cr, _bank, counterparty, amount = entries[0]
        self.assertEqual((dr, cr, counterparty, amount), ("311", "377", self.pfu, Decimal("2500")))
        values = self.claim(claim.name)
        self.assertEqual((values.pfu_status, str(values.pfu_paid_on)), ("paid", "2026-03-25"))

        doc.cancel()
        self.assertEqual(self.entries(doc.name), [])
        values = self.claim(claim.name)
        self.assertEqual((values.pfu_status, values.pfu_paid_on), ("filed", None))

    def test_partial_reimbursement_pays_the_claim_when_covered(self):
        claim = self.sick_leave()
        self.receipt(1000, claim.name, posting_date="2026-03-20")
        self.assertEqual(self.claim(claim.name).pfu_status, "filed")
        self.receipt(1500, claim.name, posting_date="2026-03-27")
        values = self.claim(claim.name)
        self.assertEqual((values.pfu_status, str(values.pfu_paid_on)), ("paid", "2026-03-27"))

    def test_sick_leave_of_another_organization_is_refused(self):
        from beeone_app.tests.factories.company import make_organization
        from beeone_app.tests.factories.payroll import make_employee, make_employee_history

        other = make_organization().name
        employee = make_employee(organization=other, hire_date="2026-01-01").name
        make_employee_history(employee=employee, period="2026-01-01", is_working=1, employment_type="main")
        foreign = self.sick_leave(certificate="2596002-12345678-2", organization=other, employee=employee)
        with self.assertRaisesRegex(frappe.ValidationError, "не є заявою-розрахунком ПФУ організації"):
            self.receipt(2500, foreign.name, submit=False)

    def test_kind_fills_the_pfu_counterparty_and_the_claim_amount(self):
        from beeone_app.money.doctype.bank_receipt import bank_receipt_form

        claim = self.sick_leave()
        self.receipt(1000, claim.name)
        doc = frappe.new_doc("Bank Receipt")
        doc.update({"organization": self.org, "bank_account": self.bank, "currency": self.currency, "document_amount": 0,
                    "operation_kind": "pfu_reimbursement"})
        bank_receipt_form.on_change_operation_kind(doc)
        self.assertEqual(doc.counterparty, self.pfu)
        doc.sick_leave = claim.name
        bank_receipt_form.pfu_settlements.on_change_sick_leave(doc)
        self.assertEqual(doc.document_amount, 1500)

    def test_the_sick_leave_is_cleared_for_other_kinds(self):
        from beeone_app.tests.factories.finance import make_income_expense_item

        claim = self.sick_leave()
        income = make_income_expense_item(item_kind="income").name
        doc = self.receipt(100, claim.name, submit=False, operation_kind="other", income_expense_item=income,
                           business_line=frappe.db.get_single_value("BeeOne Settings", "default_business_line"))
        self.assertIsNone(doc.sick_leave)

    # ------------------------------------------------------------ AC2: the bank statement

    def statement_line(self, amount=2500, **values):
        from beeone_app.tests.factories.money import make_bank_statement_line

        data = {
            "counterparty_code": "00035323",
            "counterparty_name": "ГУ ПФУ в м. Києві",
            "payment_purpose": f"Фінансування допомоги з тимчасової непрацездатності, ЕЛН № {CERTIFICATE}",
        }
        data.update(values)
        return make_bank_statement_line(bank_account=self.bank, amount=amount, operation_date="2026-03-25", **data)

    def test_statement_line_of_the_pfu_is_recognized_as_reimbursement(self):
        from beeone_app.money.bank_exchange.create_documents import create_documents
        from beeone_app.money.bank_exchange.recognize import recognize_line

        claim = self.sick_leave()
        line = self.statement_line()
        self.assertEqual(recognize_line(line.name), "matched")
        values = frappe.db.get_value("Bank Statement Line", line.name,
                                     ["counterparty", "suggested_kind", "suggested_document_type", "suggested_document"], as_dict=True)
        self.assertEqual(
            (values.counterparty, values.suggested_kind, values.suggested_document_type, values.suggested_document),
            (self.pfu, "pfu_reimbursement", "Sick Leave", claim.name),
        )
        result = create_documents([line.name], auto_post=True)
        self.assertEqual((result["created_documents"], result["errors"]), (1, 0), result)
        doc = frappe.get_doc("Bank Receipt", result["documents"][0])
        self.assertEqual((doc.docstatus, doc.operation_kind, doc.counterparty, doc.sick_leave), (1, "pfu_reimbursement", self.pfu, claim.name))
        self.assertEqual(self.claim(claim.name).pfu_status, "paid")

    def test_pfu_by_the_code_of_the_pfu_counterparty_and_the_claim_by_amount(self):
        from beeone_app.money.bank_exchange.recognize import recognize_line

        frappe.db.set_value("Counterparty", self.pfu, "edrpou", "42098368")
        claim = self.sick_leave()
        line = self.statement_line(counterparty_code="42098368", counterparty_name="ГУ у м. Києві",
                                   payment_purpose="Відшкодування за заявою-розрахунком")
        recognize_line(line.name)
        values = frappe.db.get_value("Bank Statement Line", line.name, ["counterparty", "suggested_kind", "suggested_document"], as_dict=True)
        self.assertEqual((values.counterparty, values.suggested_kind, values.suggested_document), (self.pfu, "pfu_reimbursement", claim.name))

    def test_other_receipts_are_not_the_pfu(self):
        from beeone_app.money.bank_exchange.recognize import recognize_line
        from beeone_app.tests.factories.counterparties import make_counterparty

        customer = make_counterparty(is_customer=1, counterparty_name="ТОВ Покупець 2596").name
        line = self.statement_line(counterparty_code="", counterparty_name="ТОВ Покупець 2596", payment_purpose="Оплата за товар",
                                   counterparty=customer)
        recognize_line(line.name)
        self.assertEqual(frappe.db.get_value("Bank Statement Line", line.name, "suggested_kind"), "customer_payment")
        payment = self.statement_line(amount=-2500, payment_purpose="Повернення ПФУ")
        recognize_line(payment.name)
        self.assertNotEqual(frappe.db.get_value("Bank Statement Line", payment.name, "suggested_kind"), "pfu_reimbursement")

    # ------------------------------------------------------------ AC3: the report and the balance of 377

    def test_report_debt_of_the_pfu_equals_the_balance_of_377(self):
        from beeone_app.ledger import queries
        from beeone_app.payroll.report.pfu_sick_leave_settlements import pfu_sick_leave_settlements as report

        claim = self.sick_leave()
        # an accrual posted before the organization had its PFU counterparty keeps the empty subconto (ЗП-1 of T-2559)
        frappe.db.set_value("Organization", self.org, "pfu_counterparty", None)
        old = self.accrual(1000, period="2026-02-01")
        frappe.db.set_value("Organization", self.org, "pfu_counterparty", self.pfu)
        new = self.accrual(1500)
        self.assertEqual([e[:4] for e in self.entries(old.name, "377")], [("377", "661", None, self.employee)])
        self.assertEqual([e[:3] for e in self.entries(new.name, "377")], [("377", "661", self.pfu)])
        self.receipt(1000, claim.name, posting_date="2026-03-20")

        columns, rows, _message, _chart, summary = report.execute(
            {"organization": self.org, "date_from": "2026-03-01", "date_to": "2026-03-31"})
        totals = {item["label"]: item["value"] for item in summary}
        self.assertEqual(totals["PFU Debt at Start"], 1000)
        self.assertEqual(totals["Accrued at PFU Expense"], 1500)
        self.assertEqual(totals["Received from PFU"], 1000)
        self.assertEqual(totals["PFU Debt at End (balance 377)"], 1500)
        ledger = sum(Decimal(str(row["amount"])) for row in queries.balance(self.org, ["377"], frappe.utils.getdate("2026-04-01")))
        raw = frappe.db.sql(
            """select coalesce(sum(case when account_dr = '377' then amount else 0 end)
                             - sum(case when account_cr = '377' then amount else 0 end), 0)
            from `tabLedger Entry` where organization = %s and posting_date <= '2026-03-31'""", self.org)[0][0]
        self.assertEqual(Decimal(str(raw)), Decimal("1500"))
        self.assertEqual(ledger, Decimal("1500"))
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row.name, row.fund_amount, row.received_in_period, row.received, row.debt), (claim.name, 2500, 1000, 1000, 1500))
        self.assertEqual((totals["PFU Debt by Claims"], totals["Difference"]), (1500, 0))
        self.assertIn("debt", [c["fieldname"] for c in columns])

    def test_report_leaves_out_other_debtors_of_377(self):
        from beeone_app.payroll.report.pfu_sick_leave_settlements import pfu_sick_leave_settlements as report
        from beeone_app.tests.factories.counterparties import make_counterparty
        from beeone_app.tests.factories.ledger import make_ledger_entry

        self.accrual(1500)
        # the duty of an import (МДІ-1) is a debt of the customs on 377, not of the fund
        customs = make_counterparty(counterparty_name="Київська митниця 2596").name
        make_ledger_entry(account_dr="377", account_cr="311", amount=300, organization=self.org,
                          posting_date="2026-03-10", subconto_dr_1=customs)
        summary = report.execute({"organization": self.org, "date_from": "2026-03-01", "date_to": "2026-03-31"})[4]
        totals = {item["label"]: item["value"] for item in summary}
        self.assertEqual((totals["Accrued at PFU Expense"], totals["PFU Debt at End (balance 377)"]), (1500, 1500))

    def test_report_period_is_checked(self):
        from beeone_app.payroll.report.pfu_sick_leave_settlements import pfu_sick_leave_settlements as report

        with self.assertRaisesRegex(frappe.ValidationError, "Дата початку періоду пізніша"):
            report.execute({"organization": self.org, "date_from": "2026-04-01", "date_to": "2026-03-31"})
