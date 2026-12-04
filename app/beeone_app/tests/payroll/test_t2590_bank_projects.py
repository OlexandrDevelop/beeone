"""T-2590 contracts: official Mono Privat-compatible template and approved docs.

Actual PostgreSQL Bank Payment postings; no mocked payroll movements.
"""

import csv
import io
from decimal import Decimal

import frappe
from frappe.utils.file_manager import save_file

from beeone_app.payroll import bank_projects as bank
from beeone_app.payroll.statement_payments import payout_rows, refresh_statement
from beeone_app.payroll.settlements import debt_for
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_bank_account, make_organization
from beeone_app.tests.factories.ledger import make_ledger_policy
from beeone_app.tests.factories.money import make_cash_flow_item, make_bank_payment, post_cash_balance
from beeone_app.tests.factories.payroll import make_employee, make_payroll_statement, make_payroll_settlements_row

IBAN = 'UA213223130000026007233566001'
OTHER_IBAN = 'UA533052990000026204001879837'


class TestBankProjects(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache

        for key, value in {'use_payroll': 1, 'accounting_currency': 'UAH', 'accounting_start_date': '2026-01-01'}.items():
            frappe.db.set_single_value('BeeOne Settings', key, value)
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)
        self.org = make_organization().name
        make_ledger_policy(organization=self.org)
        self.account = make_bank_account(owner=self.org).name
        self.flow = make_cash_flow_item(title=frappe.generate_hash(), direction='payment').name
        self.project = frappe.get_doc(dict(doctype='Salary Project', title='T2590 ' + frappe.generate_hash(),
            organization=self.org, bank='privat', contract_number='ЗП-2590', file_format='privat_mono_csv',
            bank_account=self.account, cash_flow_item=self.flow)).insert(ignore_permissions=True)
        self.employees = [make_employee(organization=self.org, payout_method='card', iban=IBAN) for _ in range(2)]
        for employee, amount in zip(self.employees, (1000.25, 600)):
            make_payroll_settlements_row(organization=self.org, employee=employee.name, amount=amount)
        self.sheet = make_payroll_statement(organization=self.org, payout_method='card', cash_account_type='Bank Account',
            cash_account=self.account, salary_project=self.project.name,
            employees=[dict(employee=e.name, amount=a, iban=OTHER_IBAN) for e, a in zip(self.employees, (1000.25, 600))])
        self.sheet.approve()
        post_cash_balance(organization=self.org, cash_kind='bank', cash_account=self.account,
            currency='UAH', amount_currency=10000, date='2026-01-01')

    def export(self):
        result = bank.export_statement(self.sheet.name)
        return frappe.get_doc('Payroll Bank Export', result['name'])

    def result_file(self, batch, indices=(0, 1), statuses=('rejected', 'credited'), reference='BANK-T2590'):
        stream = io.StringIO(newline='')
        writer = csv.writer(stream, delimiter=';', lineterminator='\r\n')
        writer.writerow(('INN', 'RLSUM', 'STATUS', 'REASON', 'REFERENCE', 'DATE'))
        for i, status in zip(indices, statuses):
            row = batch.employees[i]
            writer.writerow((row.tax_id, f'{row.amount:.2f}', status,
                'Рахунок заблоковано' if status == 'rejected' else '', reference + str(i), '2026-04-01'))
        return self.file(stream.getvalue())

    def file(self, content):
        return save_file('result-' + frappe.generate_hash() + '.csv', content,
            'Payroll Statement', self.sheet.name, is_private=1).file_url

    def entries(self, payment):
        return frappe.get_all('Ledger Entry', filters={'registrar_type': 'Bank Payment', 'registrar': payment},
            fields=['name', 'account_dr', 'account_cr', 'amount', 'subconto_dr_1'])

    def bank_template_accepts(self, content):
        """Independent checks from Mono's published four-field table and CSV money rules.

        Source: .../shablon-bez-iban-iz-chotyrma-poliamy and
        .../osoblyvosti-formativ-csv-xls-i-xlsx, retrieved 2026-11-28.
        This is a local structural check, not a claim of live-bank upload.
        """
        self.assertTrue(content.startswith(b'\xef\xbb\xbf'))
        self.assertIn(b'\r\n', content)
        rows = list(csv.reader(io.StringIO(content.decode('utf-8-sig')), delimiter=';'))
        self.assertEqual(rows.pop(0), ['RLSUM', 'LSTBL', 'INN', 'RLKOD'])
        for amount, number, tax_id, full_name in rows:
            self.assertRegex(amount, r'^\d+\.\d{2}$')
            self.assertGreaterEqual(Decimal(amount), 1)
            self.assertLessEqual(Decimal(amount), 10000000000)
            self.assertTrue(number)
            self.assertRegex(tax_id, r'^\d{10}$')
            self.assertTrue(full_name)
        return rows

    def test_ac1_privat_and_mono_accept_official_structure(self):
        for salary_bank in ('privat', 'mono'):
            project = frappe.get_doc(dict(doctype='Salary Project', title=salary_bank, organization=self.org,
                bank=salary_bank, contract_number='123', file_format='privat_mono_csv',
                bank_account=self.account, cash_flow_item=self.flow)).insert(ignore_permissions=True)
            frappe.db.set_value('Payroll Statement', self.sheet.name, 'salary_project', project.name)
            batch = self.export()
            file = frappe.get_doc('File', {'file_url': batch.export_file})
            with open(file.get_full_path(), 'rb') as exported:
                content = exported.read()
            rows = self.bank_template_accepts(content)
            self.assertEqual(rows[0], ['1000.25', self.employees[0].employee_number,
                batch.employees[0].tax_id, frappe.db.get_value('Individual', self.employees[0].individual, 'full_name')])
            self.assertEqual(rows[1][0], '600.00')  # no integer => kopeck ambiguity
            self.assertTrue(file.is_private)
            self.assertFalse(frappe.db.exists('Bank Payment', {'payroll_sheet': self.sheet.name}))

    def test_ac2_account_snapshot_comes_from_employee_not_statement_row(self):
        batch = self.export()
        self.assertEqual([r.iban for r in batch.employees], [IBAN, IBAN])
        frappe.db.set_value('Employee', self.employees[1].name, 'iban', OTHER_IBAN)
        self.assertEqual(batch.reload().employees[1].iban, IBAN)
        self.assertEqual(self.export().employees[1].iban, OTHER_IBAN)

    def test_ac2_missing_or_invalid_account_rejects_whole_export(self):
        for value in ('', 'UA003223130000026007233566001'):
            frappe.db.set_value('Employee', self.employees[1].name, 'iban', value)
            with self.assertRaisesRegex(frappe.ValidationError, 'рахунок працівника'):
                self.export()
        self.assertFalse(frappe.db.exists('Payroll Bank Export', {'payroll_statement': self.sheet.name}))

    def test_ac3_mixed_result_posts_correct_employee_and_keeps_rejection_on_661(self):
        batch = self.export()
        result = bank.import_result(batch.name, self.result_file(batch))
        self.assertEqual((result['processed'], len(result['payments'])), (2, 1))
        payment = result['payments'][0]
        entries = self.entries(payment)
        self.assertEqual([(r.account_dr, r.account_cr, r.amount, r.subconto_dr_1) for r in entries],
            [('661', '311', 600, self.employees[1].name)])
        movements = frappe.get_all('Payroll Settlements', filters={'registrar_type': 'Bank Payment', 'registrar': payment},
            fields=['employee', 'amount'])
        self.assertEqual([(r.employee, r.amount) for r in movements], [(self.employees[1].name, -600)])
        self.sheet.reload()
        self.assertEqual((self.sheet.paid_amount, self.sheet.state), (600, 'partially_paid'))
        self.assertEqual([r.paid for r in self.sheet.employees], [0, 600])
        self.assertEqual(self.sheet.employees[0].bank_credit_status, 'Не зараховано')
        self.assertEqual(self.sheet.employees[0].bank_rejection_reason, 'Рахунок заблоковано')
        self.assertEqual(debt_for(self.employees[0].name, self.sheet.pay_period, '2026-04-02', self.org), 1000.25)
        self.assertFalse(frappe.db.exists('Payroll Deposit', {'payroll_statement': self.sheet.name}))
        self.assertEqual(payout_rows(self.sheet.name), [dict(employee=self.employees[0].name, amount=1000.25, iban=OTHER_IBAN)])
        self.sheet.save(ignore_permissions=True)
        refresh_statement(self.sheet.name)
        self.assertEqual(self.sheet.reload().paid_amount, 600)

    def test_repeated_file_is_idempotent_even_when_statement_fully_paid(self):
        batch = self.export()
        file_url = self.result_file(batch, statuses=('credited', 'credited'))
        first = bank.import_result(batch.name, file_url)
        second = bank.import_result(batch.name, file_url)
        self.assertEqual(second, dict(payments=[], processed=0))
        self.assertEqual(len(first['payments']), 2)
        self.assertEqual(self.sheet.reload().state, 'paid')
        self.assertEqual(len(frappe.get_all('Bank Payment', filters={'payroll_sheet': self.sheet.name})), 2)

    def test_rejected_employee_can_be_reexported_and_paid(self):
        batch = self.export()
        bank.import_result(batch.name, self.result_file(batch))
        retry = self.export()
        self.assertEqual(len(retry.employees), 1)
        self.assertEqual(retry.employees[0].employee, self.employees[0].name)
        bank.import_result(retry.name, self.result_file(retry, indices=(0,), statuses=('credited',), reference='RETRY'))
        self.assertEqual(self.sheet.reload().paid_amount, 1600.25)
        self.assertEqual(self.sheet.employees[0].bank_credit_status, 'Зараховано')
        self.assertEqual(self.sheet.employees[0].bank_rejection_reason, '')

    def test_partial_register_and_conflicting_repeat(self):
        batch = self.export()
        bank.import_result(batch.name, self.result_file(batch, indices=(1,), statuses=('credited',)))
        self.assertEqual(batch.reload().employees[0].credit_status, 'pending')
        with self.assertRaisesRegex(frappe.ValidationError, 'Суперечливий'):
            bank.import_result(batch.name, self.result_file(batch, indices=(1,), statuses=('rejected',)))
        self.assertEqual(self.sheet.reload().paid_amount, 600)

    def test_duplicate_bank_reference_across_exports_rejected(self):
        one, two = self.export(), self.export()
        bank.import_result(one.name, self.result_file(one, indices=(1,), statuses=('credited',)))
        with self.assertRaisesRegex(frappe.ValidationError, 'операцію вже використано'):
            bank.import_result(two.name, self.result_file(two, indices=(1,), statuses=('credited',)))
        self.assertEqual(two.reload().employees[1].credit_status, 'pending')

    def test_stale_export_cannot_overpay_or_override_paid_row_with_rejection(self):
        one, two = self.export(), self.export()
        bank.import_result(one.name, self.result_file(one, indices=(1,), statuses=('credited',)))
        for status in ('credited', 'rejected'):
            with self.assertRaisesRegex(frappe.ValidationError, 'перевищує невиплачений залишок'):
                bank.import_result(two.name, self.result_file(two, indices=(1,), statuses=(status,), reference='OTHER'))
        self.assertEqual(self.sheet.reload().employees[1].bank_credit_status, 'Зараховано')

    def test_malformed_or_mismatched_register_does_not_post_anything(self):
        batch = self.export()
        good = frappe.get_doc('File', {'file_url': self.result_file(batch, statuses=('credited', 'credited'))}).get_content()
        if isinstance(good, bytes):
            good = good.decode('utf-8')
        variants = [good.replace('600.00', '601.00'), good.replace('credited', 'unknown'),
            good.replace('2026-04-01', '2026-02-30'), good.replace('1000.25', 'NaN'),
            good.replace(batch.employees[1].tax_id, batch.employees[0].tax_id)]
        for value in variants:
            with self.assertRaises(frappe.ValidationError):
                bank.import_result(batch.name, self.file(value))
        self.assertFalse(frappe.db.exists('Bank Payment', {'payroll_sheet': self.sheet.name}))
        self.assertEqual(self.sheet.reload().paid_amount, 0)

    def test_posting_failure_rolls_back_prior_rows_in_same_file(self):
        batch = self.export()
        # Incoming balance is 10000; remove 9000 => first credit fits, second fails.
        post_cash_balance(organization=self.org, cash_kind='bank', cash_account=self.account,
            currency='UAH', amount_currency=9000, kind='expense', date='2026-01-02')
        with self.as_user(['Бухгалтер-обліковець', 'Бухгалтер із зарплати', 'Бачити зарплату']):
            # Amount 600 is posted first; 1000.25 cannot then be covered.
            with self.assertRaises(frappe.ValidationError):
                bank.import_result(batch.name, self.result_file(batch, indices=(1, 0), statuses=('credited', 'credited')))
        self.assertFalse(frappe.db.exists('Bank Payment', {'payroll_sheet': self.sheet.name}))
        self.assertEqual([r.credit_status for r in batch.reload().employees], ['pending', 'pending'])
        self.assertEqual(self.sheet.reload().paid_amount, 0)

    def test_cancel_and_repost_preserve_recipient_and_immutable_bank_evidence(self):
        batch = self.export()
        file_url = self.result_file(batch, indices=(1,), statuses=('credited',))
        payment = frappe.get_doc('Bank Payment', bank.import_result(batch.name, file_url)['payments'][0])
        payment.repost()
        self.assertEqual([(r.subconto_dr_1, r.amount) for r in self.entries(payment.name)], [(self.employees[1].name, 600)])
        for field, value in [('document_amount', 601), ('payroll_employee', self.employees[0].name), ('payroll_bank_export', None)]:
            payment.reload()
            payment.set(field, value)
            with self.assertRaisesRegex(frappe.ValidationError, 'незмінні'):
                payment.save(ignore_permissions=True)
        payment.reload().cancel()
        self.assertEqual(self.sheet.reload().paid_amount, 0)
        self.assertEqual(self.sheet.employees[1].bank_credit_status, 'Скасовано')
        with self.assertRaisesRegex(frappe.ValidationError, 'Платіж скасовано'):
            bank.import_result(batch.name, file_url)

    def test_ordinary_payment_still_distributes_in_row_order(self):
        payment = make_bank_payment(organization=self.org, bank_account=self.account, payroll_sheet=self.sheet.name,
            operation_kind='payroll', document_amount=1200.25, posting_date='2026-04-01', reflect_in_ledger=1,
            cash_flow_item=self.flow)
        payment.submit()
        self.assertEqual(sorted((r.subconto_dr_1, r.amount) for r in self.entries(payment.name)),
            sorted([(self.employees[0].name, 1000.25), (self.employees[1].name, 200)]))

    def test_schema_migration_on_populated_postgresql_preserves_references_and_unique_conflicts(self):
        self.assertEqual(frappe.db.db_type, 'postgres')
        batch = self.export()
        payment = bank.import_result(batch.name, self.result_file(batch))['payments'][0]
        entries = self.entries(payment)
        snapshot = batch.reload().as_dict()
        for _ in range(2):
            for module, doctype in [('payroll', 'salary_project'), ('payroll', 'payroll_bank_export_employee'),
                    ('payroll', 'payroll_bank_export'), ('payroll', 'payroll_statement_employee'),
                    ('payroll', 'payroll_statement'), ('money', 'bank_payment')]:
                frappe.reload_doc(module, 'doctype', doctype, force=True)
        self.assertEqual(batch.reload().as_dict(), snapshot)
        self.assertEqual(self.entries(payment), entries)
        self.assertEqual(frappe.db.get_value('Bank Payment', payment,
            ['payroll_sheet', 'payroll_employee', 'payroll_bank_export']),
            (self.sheet.name, self.employees[1].name, batch.name))
        # Conflict is rejected, not resolved by overwriting the existing referenced result.
        other = self.export()
        with self.assertRaisesRegex(frappe.ValidationError, 'операцію вже використано'):
            url = self.result_file(other, indices=(0,), statuses=('credited',))
            content = frappe.get_doc('File', {'file_url': url}).get_content()
            bank.import_result(other.name, self.file(content.replace('BANK-T25900', 'BANK-T25901')))
        self.assertEqual(self.entries(payment), entries)

    def test_permissions_and_immutable_export(self):
        batch = self.export()
        file_url = self.result_file(batch)
        with self.as_user(['Кадровик']):
            with self.assertRaises(frappe.PermissionError):
                bank.export_statement(self.sheet.name)
            with self.assertRaises(frappe.PermissionError):
                bank.import_result(batch.name, file_url)
            self.assertFalse(frappe.has_permission('Payroll Bank Export', 'read', batch))
        batch.employees[0].amount = 1
        with self.assertRaisesRegex(frappe.ValidationError, 'лише командами'):
            batch.save(ignore_permissions=True)

    def test_project_organization_and_account_must_match(self):
        other = make_bank_account().name
        self.project.bank_account = other
        with self.assertRaisesRegex(frappe.ValidationError, 'рахунку організації'):
            self.project.save(ignore_permissions=True)
        frappe.db.set_value('Payroll Statement', self.sheet.name, 'cash_account', other)
        with self.assertRaisesRegex(frappe.ValidationError, 'не відповідає організації'):
            self.export()
