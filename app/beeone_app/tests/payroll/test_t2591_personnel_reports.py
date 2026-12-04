"""T-2591 contract: docs/зарплата/звіт-розрахунки-з-персоналом.md.

Real PostgreSQL register facts and independent existing OSV report; no query mocks.
"""

from datetime import timedelta

import frappe
from frappe.beeone.registers.posting import Moment
from frappe.utils import get_datetime, getdate

from beeone_app.payroll.report.earnings_deductions_analysis.earnings_deductions_analysis import (
    execute as analysis,
)
from beeone_app.payroll.report.personnel_settlements.personnel_settlements import (
    execute as settlements,
)
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_business_unit, make_organization
from beeone_app.tests.factories.inventory import put_record
from beeone_app.tests.factories.ledger import make_ledger_policy
from beeone_app.tests.factories.payroll import (
    make_earning_deduction_kind,
    make_employee,
    make_payroll_register_row,
)


class TestPersonnelReports(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization().name
        make_ledger_policy(organization=self.org)
        self.emp = make_employee(organization=self.org).name
        self.other = make_employee(organization=self.org).name
        self.filters = {'organization': self.org, 'date_from': '2026-03-01', 'date_to': '2026-04-30'}

    def entry(self, dr, cr, amount, date, employee=None, **kw):
        from frappe.beeone.registers.record_set import RecordSet, register_write

        employee = employee or self.emp
        if dr == '661':
            kw.setdefault('subconto_dr_1', employee)
        if cr == '661':
            kw.setdefault('subconto_cr_1', employee)
        doctype = kw.pop('registrar_type', 'Ledger Operation')
        name = 'T2591-' + frappe.generate_hash()
        with register_write():
            RecordSet('Ledger Entry', doctype, name).replace([dict(account_dr=dr,
                account_cr=cr, amount=amount, organization=self.org, posting_date=date, **kw)])
        return frappe._dict(registrar=name, registrar_type=doctype)

    def populate(self):
        self.entry('23', '661', 300, '2026-02-28')
        self.entry('23', '661', 1000, '2026-03-01', registrar_type='Payroll Accrual')
        self.entry('661', '6415', 200, '2026-03-31', registrar_type='Payroll Accrual')
        self.payment = self.entry('661', '301', 500, '2026-03-31', registrar_type='Cash Payment')
        self.entry('661', '662', 100, '2026-04-01', registrar_type='Payroll Deposit')
        self.entry('23', '661', -50, '2026-04-30', registrar_type='Payroll Accrual')
        self.entry('661', '311', 80, '2026-04-30', employee=self.other, registrar_type='Bank Payment')
        self.entry('661', '661', 20, '2026-04-30', subconto_cr_1=self.other)
        self.entry('23', '661', 9000, '2026-05-01')

    def test_balances_turnovers_and_osv_on_same_populated_postgres(self):
        from beeone_app.ledger.report.ledger_trial_balance import (
            ledger_trial_balance as osv,
        )

        self.assertEqual(frappe.db.db_type, 'postgres')
        self.populate()
        _, rows = settlements(self.filters)
        total = rows[-1]
        self.assertEqual([total[k] for k in ('opening', 'accrued', 'withheld', 'paid', 'other_debit', 'closing')],
            [300, 970, 200, 580, 120, 370])
        args = frappe._dict(osv.defaults())
        args.update(date_from=self.filters['date_from'], date_to=self.filters['date_to'],
            organizations=[self.org], accounts=['661'], expanded_balance=1)
        ledger = next(r for r in osv.data(args) if r.get('account_code') == '661')
        self.assertEqual(total['opening'], ledger['opening_cr'] - ledger['opening_dr'])
        self.assertEqual(total['closing'], ledger['closing_cr'] - ledger['closing_dr'])
        self.assertEqual(total['accrued'], ledger['turnover_cr'])
        self.assertEqual(total['withheld'] + total['paid'] + total['other_debit'], ledger['turnover_dr'])
        march = next(r for r in rows if r.get('employee') == self.emp and r['month'] == getdate('2026-03-01'))
        april = next(r for r in rows if r.get('employee') == self.emp and r['month'] == getdate('2026-04-01'))
        self.assertEqual((march['opening'], march['closing'], april['opening'], april['closing']), (300, 600, 600, 430))
        overpaid = next(r for r in rows if r.get('employee') == self.other)
        self.assertEqual(overpaid['closing'], -60)

    def test_debt_only_exact_dates_and_document_links(self):
        self.populate()
        _, rows = settlements({**self.filters, 'date_from': '2026-03-15', 'date_to': '2026-03-31', 'details': 1})
        self.assertEqual(rows[-1]['opening'], 1300)
        self.assertEqual(rows[-1]['closing'], 600)
        detail = next(r for r in rows if r.get('registrar') == self.payment.registrar)
        self.assertEqual((detail['registrar_type'], detail['paid']), ('Cash Payment', 500))
        self.assertIsNone(detail['closing'])
        _, rows = settlements({**self.filters, 'date_from': '2026-06-01', 'date_to': '2026-06-30'})
        self.assertEqual(rows[-1]['opening'], rows[-1]['closing'])
        self.assertEqual(rows[-1]['accrued'], 0)
        self.assertTrue(any(r.get('employee') == self.emp for r in rows))
        self.assertTrue(all(not r.get('bold') for r in rows))

    def test_analysis_groups_kinds_departments_and_preserves_storno(self):
        departments = [make_business_unit().name for _ in range(2)]
        kind = make_earning_deduction_kind().name
        for dept, record, amount in [(departments[0], 'accrued', 1000), (departments[0], 'accrued', -50),
                (departments[1], 'accrued', 400), (departments[0], 'withheld', 100),
                (departments[1], 'employer_contribution', 88)]:
            put_record('Payroll Register', 'expense' if amount < 0 else 'receipt',
                moment=Moment(getdate('2026-03-31'), timedelta(0), get_datetime('2026-03-31'), ''),
                organization=self.org, employee=self.emp, pay_period='2026-03-01',
                department=dept, earning_kind=kind, record_kind=record, amount=amount)
        make_payroll_register_row(amount=99999)  # unrelated organization
        _, rows = analysis(self.filters)
        self.assertEqual(len(rows), 4)
        accrued = {r.department: r.accrued for r in rows if r.record_kind == 'accrued'}
        self.assertEqual(accrued, {departments[0]: 950, departments[1]: 400})
        self.assertEqual(sum(r.withheld for r in rows), 100)
        self.assertEqual(sum(r.employer_contribution for r in rows), 88)
        self.assertEqual({r.earning_kind for r in rows}, {kind})
        _, detail = analysis({**self.filters, 'details': 1})
        self.assertEqual(len(detail), 5)
        self.assertTrue(all(r.registrar and r.registrar_type for r in detail))

    def test_employee_scope_and_empty_results(self):
        self.populate()
        _, rows = settlements({**self.filters, 'employee': self.other})
        self.assertEqual(rows[-1]['closing'], -60)
        self.assertEqual({r['employee'] for r in rows if not r.get('is_total')}, {self.other})
        _, rows = analysis({**self.filters, 'employee': self.other})
        self.assertEqual(rows, [])

    def test_permissions_and_invalid_period(self):
        with self.as_user(['Кадровик']):
            for report in (settlements, analysis):
                with self.assertRaises(frappe.PermissionError):
                    report(self.filters)
        for report in (settlements, analysis):
            with self.assertRaises(frappe.ValidationError):
                report({**self.filters, 'date_to': '2026-01-01'})
            with self.assertRaises(frappe.ValidationError):
                report({})

    def test_report_metadata_and_hub_contract(self):
        import json
        from pathlib import Path

        from beeone_app.core.desk import HUBS
        from beeone_app.payroll.platform import DESK

        groups = next(hub[3] for hub in HUBS if hub[0] == 'hr_payroll')
        targets = {target for label, target in dict(groups)['Звіти']}
        for name, slug in [('Personnel Settlements', 'personnel_settlements'),
                ('Earnings Deductions Analysis', 'earnings_deductions_analysis')]:
            self.assertIn(name, targets)
            self.assertTrue(any(r.get('doctype') == name and r.get('subsection') == 'Звіти'
                for r in DESK['payroll'] if isinstance(r, dict)))
            path = Path(frappe.get_app_path('beeone_app', 'payroll', 'report', slug, slug + '.json'))
            metadata = json.loads(path.read_text())
            self.assertEqual(metadata['report_type'], 'Script Report')
            self.assertEqual(metadata['roles'], [{'role': 'Бачити зарплату'}])
        self.assertTrue({'Payroll Register', 'Payroll Settlements'} <= targets)
