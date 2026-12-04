"""T-2588 source contract: docs/зарплата/платіжна-відомість.md, «Депонування».

Real PostgreSQL posting, rollback and additive migration; no posting mocks.
"""

import frappe
from frappe.utils import getdate, nowdate

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_bank_account
from beeone_app.tests.factories.ledger import make_ledger_policy, make_ledger_entry
from beeone_app.tests.factories.money import make_cash_payment, make_bank_payment, post_cash_balance, make_cash_flow_item
from beeone_app.tests.factories.payroll import (
    make_payroll_statement, make_employee, make_payroll_settlements_row, make_work_schedule,
)
from beeone_app.payroll import deposits
from beeone_app.payroll.statement_payments import payout_rows
from beeone_app.payroll.report.depositors.depositors import data
from beeone_app.payroll.settlements import debt_for


class TestDeposits(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache

        for key, value in {'use_payroll': 1, 'accounting_currency': 'UAH', 'accounting_start_date': '2026-01-01'}.items():
            frappe.db.set_single_value('BeeOne Settings', key, value)
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)
        self.schedule = make_work_schedule()
        self.sheet = make_payroll_statement(funding_source='bank', cash_received_date='2026-03-27',
            cash_work_schedule=self.schedule.name)
        self.org = self.sheet.organization
        self.flow = make_cash_flow_item(title='T2588 ' + frappe.generate_hash(), direction='payment').name
        make_ledger_policy(organization=self.org)
        self.employees = [make_employee(organization=self.org, payout_method='cash') for _ in range(2)]
        for emp, amount in zip(self.employees, (1000, 600)):
            make_payroll_settlements_row(organization=self.org, employee=emp.name, amount=amount)
            self.sheet.append('employees', dict(employee=emp.name, amount=amount))
        self.sheet.save(ignore_permissions=True)
        self.sheet.approve()
        post_cash_balance(organization=self.org, cash_kind='cash', cash_account=self.sheet.cash_account,
            currency='UAH', amount_currency=10000, date='2026-01-01')

    def deposit(self):
        name = deposits.deposit_unpaid(self.sheet.name, [self.employees[0].name])
        return frappe.get_doc('Payroll Deposit', name)

    def statement(self, dep, method='cash'):
        account = self.sheet.cash_account if method == 'cash' else make_bank_account(owner=self.org).name
        if method == 'card':
            post_cash_balance(organization=self.org, cash_kind='bank', cash_account=account,
                currency='UAH', amount_currency=10000, date='2026-01-01')
            frappe.db.set_value('Employee', self.employees[0].name, 'iban', 'UA213223130000026007233566001')
        doc = deposits.make_deposit_statement(dep.name, method, account)
        doc.insert(ignore_permissions=True)
        doc.approve()
        return doc

    def payment(self, sheet, amount):
        values = dict(organization=self.org, payroll_sheet=sheet.name, operation_kind='payroll',
            document_amount=amount, posting_date=nowdate(), reflect_in_ledger=1, cash_flow_item=self.flow)
        if sheet.payout_method == 'cash':
            doc = make_cash_payment(cash_box=sheet.cash_account, **values)
        else:
            doc = make_bank_payment(bank_account=sheet.cash_account, **values)
        doc.submit()
        return doc

    def entries(self, doc):
        return frappe.get_all('Ledger Entry', filters={'registrar_type': doc.doctype, 'registrar': doc.name},
            fields=['account_dr', 'account_cr', 'amount', 'subconto_dr_1', 'subconto_cr_1'])

    def test_ac1_one_action_reclassifies_selected_employee(self):
        dep = self.deposit()
        entries = self.entries(dep)
        self.assertEqual(dep.docstatus, 1)
        self.assertEqual(len(entries), 1)
        row = entries[0]
        self.assertEqual((row.account_dr, row.account_cr, row.amount), ('661', '662', 1000))
        self.assertEqual((row.subconto_dr_1, row.subconto_cr_1), (self.employees[0].name, self.employees[0].name))
        self.assertEqual(debt_for(self.employees[0].name, self.sheet.pay_period, nowdate(), self.org), 0)
        self.sheet.reload()
        self.assertEqual(self.sheet.paid_amount, 0)
        self.assertEqual(payout_rows(self.sheet.name), [dict(employee=self.employees[1].name, amount=600, iban=None)])
        with self.assertRaises(frappe.ValidationError):
            self.deposit()
        self.assertEqual(len(self.entries(dep)), 1)

    def test_ac2_cash_partial_and_full_payment(self):
        dep = self.deposit()
        sheet = self.statement(dep)
        self.assertEqual(sheet.employees[0].balance, 1000)
        first = self.payment(sheet, 250)
        self.assertEqual([(r.account_dr, r.account_cr, r.amount) for r in self.entries(first)], [('662', '301', 250)])
        self.assertFalse(frappe.db.exists('Payroll Settlements', {'registrar_type': first.doctype, 'registrar': first.name}))
        self.assertEqual(deposits.available(dep)[self.employees[0].name], 750)
        first.repost()
        self.assertEqual([(r.account_dr, r.account_cr, r.amount) for r in self.entries(first)], [('662', '301', 250)])
        self.assertEqual(deposits.available(dep)[self.employees[0].name], 750)
        last = self.payment(sheet, 750)
        self.assertEqual(deposits.available(dep)[self.employees[0].name], 0)
        self.assertEqual(data(self.org, '2026-01-01', nowdate())[0].balance, 0)
        sheet.reload()
        self.assertEqual((sheet.paid_amount, sheet.state), (1000, 'paid'))
        with self.assertRaises(frappe.ValidationError):
            dep.cancel()
        last.cancel()
        self.assertEqual(deposits.available(dep)[self.employees[0].name], 750)
        first.cancel()
        dep.reload().cancel()
        self.assertEqual(debt_for(self.employees[0].name, self.sheet.pay_period, nowdate(), self.org), 1000)

    def test_ac2_bank_payment(self):
        dep = self.deposit()
        sheet = self.statement(dep, 'card')
        payment = self.payment(sheet, 1000)
        self.assertEqual([(r.account_dr, r.account_cr, r.amount) for r in self.entries(payment)], [('662', '311', 1000)])
        self.assertEqual(deposits.available(dep)[self.employees[0].name], 0)

    def test_competing_statements_cannot_overpay(self):
        dep = self.deposit()
        one, two = self.statement(dep), self.statement(dep)
        self.payment(one, 600)
        with self.assertRaises(frappe.ValidationError):
            self.payment(two, 500)
        self.assertEqual(deposits.available(dep)[self.employees[0].name], 400)

    def test_editing_posted_payment_cannot_spend_another_statements_deposit(self):
        dep = self.deposit()
        one, two = self.statement(dep), self.statement(dep)
        first = self.payment(one, 250)
        self.payment(two, 700)
        first.document_amount = 500
        with self.assertRaises(frappe.ValidationError):
            first.save(ignore_permissions=True)
        self.assertEqual([(r.account_dr, r.amount) for r in self.entries(first)], [('662', 250)])
        self.assertEqual(deposits.available(dep)[self.employees[0].name], 50)
        first.reload()
        first.document_amount = 200
        first.save(ignore_permissions=True)
        self.assertEqual([(r.account_dr, r.amount) for r in self.entries(first)], [('662', 200)])
        self.assertEqual(deposits.available(dep)[self.employees[0].name], 100)
        one.reload()
        self.assertEqual(one.paid_amount, 200)

    def test_ac3_report_includes_manual_662_and_reconciles(self):
        self.deposit()
        make_ledger_entry(account_dr='000', account_cr='662', amount=70, organization=self.org,
            posting_date='2026-01-01', subconto_cr_1=self.employees[1].name)
        make_ledger_entry(account_dr='662', account_cr='301', amount=20, organization=self.org,
            posting_date='2026-02-01', subconto_dr_1=self.employees[1].name)
        rows = {r.employee: r for r in data(self.org, '2026-02-01', nowdate())}
        self.assertEqual((rows[self.employees[1].name].opening, rows[self.employees[1].name].debit,
            rows[self.employees[1].name].balance), (70, 20, 50))
        self.assertEqual(sum(r.balance for r in rows.values()), 1050)
        self.assertEqual(sum(r.opening + r.credit - r.debit for r in rows.values()), 1050)

    def test_ordinary_payout_excludes_deposited_employee(self):
        self.deposit()
        pay = self.payment(self.sheet, 600)
        self.assertEqual([(r.account_dr, r.subconto_dr_1, r.amount) for r in self.entries(pay)],
            [('661', self.employees[1].name, 600)])

    def test_deposit_after_partial_salary_payment_only_moves_unpaid_remainder(self):
        self.payment(self.sheet, 300)
        dep = self.deposit()
        self.assertEqual(dep.total_amount, 700)
        self.assertEqual([(r.account_dr, r.account_cr, r.amount) for r in self.entries(dep)], [('661', '662', 700)])
        self.sheet.reload()
        self.assertEqual(self.sheet.paid_amount, 300)
        self.assertEqual(payout_rows(self.sheet.name)[0]['employee'], self.employees[1].name)

    def test_deposit_has_the_accounting_flags_and_needs_the_ledger_one(self):
        """docs/бухоблік/проводки-документів.md А1б п. 6: a document with the rules ДЕП-1 and a management register has both
        flags; the deposit is the entry Дт 661 Кт 662, so it is not posted with «Відображати в бухобліку» off (T-2609)."""
        meta = frappe.get_meta('Payroll Deposit')
        self.assertTrue(meta.has_field('reflect_in_ledger') and meta.has_field('reflect_in_management'))
        dep = self.deposit()
        self.assertEqual((dep.reflect_in_ledger, dep.reflect_in_management), (1, 1))
        dep.cancel()
        doc = frappe.copy_doc(dep)
        doc.reflect_in_ledger = 0
        doc.insert(ignore_permissions=True)
        with self.assertRaisesRegex(frappe.ValidationError, 'Для депонованої зарплати потрібен бухгалтерський облік'):
            doc.submit()
        self.assertFalse(frappe.db.exists('Ledger Entry', {'registrar_type': doc.doctype, 'registrar': doc.name}))

    def test_ordinary_bank_payroll_still_debits_661(self):
        account = make_bank_account(owner=self.org).name
        employee = self.employees[0]
        frappe.db.set_value('Employee', employee.name, 'payout_method', 'card')
        sheet = make_payroll_statement(organization=self.org, payout_method='card',
            cash_account_type='Bank Account', cash_account=account,
            employees=[dict(employee=employee.name, amount=1000, iban='UA213223130000026007233566001')])
        sheet.approve()
        post_cash_balance(organization=self.org, cash_kind='bank', cash_account=account,
            currency='UAH', amount_currency=10000, date='2026-01-01')
        payment = self.payment(sheet, 1000)
        self.assertEqual([(r.account_dr, r.account_cr, r.amount) for r in self.entries(payment)], [('661', '311', 1000)])

    def test_deadline_is_automatic_inclusive_with_work_schedule_exceptions(self):
        self.assertEqual(deposits.deadline('bank', '2026-03-27', self.schedule.name), getdate('2026-04-02'))
        self.assertEqual(deposits.deadline('receipts', '2026-03-27', self.schedule.name), getdate('2026-03-31'))
        self.schedule.append('exceptions', dict(exception_date='2026-03-30', hours=0))
        self.schedule.save(ignore_permissions=True)
        self.assertEqual(deposits.deadline('bank', '2026-03-27', self.schedule.name), getdate('2026-04-03'))
        self.sheet.reload()
        self.sheet.payout_deadline = '2099-01-01'
        self.sheet.save(ignore_permissions=True)
        self.assertEqual(getdate(self.sheet.payout_deadline), getdate('2026-04-03'))

    def test_return_to_bank_is_separate_cash_order(self):
        dep = self.deposit()
        cash_return = deposits.make_cash_return(dep.name)
        self.assertEqual((cash_return.operation_kind, cash_return.document_amount, cash_return.cash_box),
            ('to_bank', 1000, self.sheet.cash_account))
        self.assertEqual(deposits.available(dep)[self.employees[0].name], 1000)

    def test_payslip_separates_deposit_from_money_paid(self):
        from beeone_app.payroll.report.payslip.payslip_data import settlements
        self.deposit()
        values = settlements(self.org, self.employees[0].name, '2026-03-01')
        self.assertEqual((values['paid'], values['deposited']), (0, 1000))

    def test_migration_preserves_populated_documents_entries_and_links(self):
        from beeone_app.payroll.setup.deposits import execute
        self.assertEqual(frappe.db.db_type, 'postgres')
        dep = self.deposit()
        statement = self.statement(dep)
        payment = self.payment(statement, 300)
        before = self.entries(dep) + self.entries(payment)
        account = frappe.get_doc('Ledger Account', '662').as_dict()
        for _ in range(2):
            frappe.reload_doc('payroll', 'doctype', 'payroll_statement', force=True)
            frappe.reload_doc('payroll', 'doctype', 'payroll_deposit', force=True)
            execute()
        self.assertEqual(self.entries(dep) + self.entries(payment), before)
        self.assertEqual(frappe.db.get_value('Payroll Statement', statement.name, 'payroll_deposit'), dep.name)
        self.assertEqual(frappe.db.get_value('Cash Payment', payment.name, 'payroll_sheet'), statement.name)
        self.assertEqual(frappe.get_doc('Ledger Account', '662').as_dict(), account)
        self.assertEqual(deposits.available(dep)[self.employees[0].name], 700)

    def test_migration_conflict_is_reported_without_rewriting_referenced_account(self):
        from beeone_app.payroll.setup.deposits import execute
        dep = self.deposit()
        before = self.entries(dep)
        frappe.db.set_value('Ledger Account', '662', 'account_kind', 'active')
        with self.assertRaisesRegex(frappe.ValidationError, '662'):
            execute()
        self.assertEqual(frappe.db.get_value('Ledger Account', '662', 'account_kind'), 'active')
        self.assertEqual(self.entries(dep), before)

    def test_deposit_command_and_report_enforce_permissions(self):
        from beeone_app.payroll.report.depositors.depositors import execute

        with self.as_user(['Кадровик']):
            with self.assertRaises(frappe.PermissionError):
                deposits.deposit_unpaid(self.sheet.name, [self.employees[0].name])
            with self.assertRaises(frappe.PermissionError):
                execute(dict(organization=self.org, date_from='2026-01-01', date_to=nowdate()))
        self.assertFalse(deposits.deposited_by_employee(self.sheet.name))
