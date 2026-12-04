"""T-2584 source contract: docs/зарплата/виконавчі-документи.md.

Real PostgreSQL documents exercise submission, cancellation, accounting, report,
payment reservations and additive migration. Allocation tests include fractional cents.
"""

from decimal import Decimal

import frappe

from beeone_app.company.settings import clear_settings_cache
from beeone_app.payroll import writs
from beeone_app.payroll.accrual_calc import recalc_deductions
from beeone_app.tests.base import HiveFirmTestCase


class TestWrits(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.company import (
            make_organization,
            make_business_unit,
            make_bank_account,
        )
        from beeone_app.tests.factories.counterparties import make_counterparty
        from beeone_app.tests.factories.finance import (
            make_business_line,
            make_income_expense_item,
        )
        from beeone_app.tests.factories.payroll import (
            make_employee,
            make_employee_history,
            make_earning_deduction_kind,
        )
        from beeone_app.payroll.setup.earning_kinds import ensure_predefined_kinds

        ensure_predefined_kinds()
        self.org = make_organization().name
        from beeone_app.tests.factories.ledger import make_ledger_policy

        make_ledger_policy(organization=self.org, period="2026-01-01")
        for key, value in {
            "accounting_start_date": "2026-01-01",
            "use_payroll": 1,
            "accounting_currency": "UAH",
            "default_organization": self.org,
        }.items():
            frappe.db.set_single_value("BeeOne Settings", key, value)
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)
        self.employee = make_employee(
            organization=self.org, hire_date="2026-01-01"
        ).name
        self.analytics = {
            "department": make_business_unit(unit_type="department").name,
            "business_line": make_business_line().name,
            "income_expense_item": make_income_expense_item().name,
        }
        make_employee_history(
            employee=self.employee,
            period="2026-01-01",
            is_working=1,
            employment_type="main",
            department=self.analytics["department"],
        )
        self.kind = make_earning_deduction_kind(calc_method="manual").name
        self.payee = make_counterparty().name
        self.account = make_bank_account(
            owner_type="counterparty", owner=self.payee
        ).name
        self.payer = make_bank_account(owner_type="organization", owner=self.org).name

    def writ(self, **values):
        data = dict(
            doctype=writs.WRIT,
            organization=self.org,
            employee=self.employee,
            payee=self.payee,
            payee_bank_account=self.account,
            document_number="EXEC-1",
            document_date="2026-01-01",
            received_date="2026-01-02",
            authority="ДВС",
            date_from="2026-01-01",
            writ_kind="other",
            monthly_amount=10000,
            total_debt=100000,
            priority=5,
        )
        data.update(values)
        return frappe.get_doc(data).insert(ignore_permissions=True)

    def accrual(self, amount=10000, period="2026-03-01"):
        doc = frappe.get_doc(
            dict(
                doctype="Payroll Accrual",
                organization=self.org,
                reflect_in_ledger=1,
                pay_period=period,
                posting_date=str(frappe.utils.get_last_day(period)),
                accruals=[
                    dict(
                        employee=self.employee,
                        earning_kind=self.kind,
                        amount=amount,
                        **self.analytics,
                    )
                ],
            )
        )
        recalc_deductions(doc)
        return doc.insert(ignore_permissions=True)

    def held(self, doc):
        return sum(
            (writs.d(r.amount) for r in doc.deductions if r.earning_kind == writs.KIND),
            Decimal(0),
        )

    def test_net_base_and_20_percent_boundary(self):
        self.writ()
        doc = self.accrual()
        self.assertEqual(
            self.held(doc), Decimal("1540.00")
        )  # (10000 - 1800 - 500) * .20
        self.assertEqual(
            next(r for r in doc.deductions if r.earning_kind == writs.KIND).base_amount,
            Decimal("7700.00"),
        )
        doc.submit()
        self.assertEqual(self.held(doc), Decimal("1540.00"))

    def test_fixed_and_percent_alimony_50_and_70(self):
        writ = self.writ(writ_kind="alimony_percent", rate_percent=100, total_debt=0)
        doc = self.accrual()
        self.assertEqual(self.held(doc), Decimal("3850.00"))
        writ.minor_child = 1
        writ.save(ignore_permissions=True)
        recalc_deductions(doc)
        self.assertEqual(self.held(doc), Decimal("5390.00"))
        writ.writ_kind, writ.monthly_amount = "alimony_fixed", 1200
        writ.save(ignore_permissions=True)
        recalc_deductions(doc)
        self.assertEqual(self.held(doc), Decimal("1200.00"))

    def test_multiple_writs_post_without_duplicate_kind_and_respect_50_percent(self):
        for _ in range(3):
            self.writ()
        doc = self.accrual()
        self.assertEqual(self.held(doc), Decimal("3850.00"))
        rows = [r for r in doc.deductions if r.earning_kind == writs.KIND]
        self.assertEqual(len(rows), 3)
        self.assertEqual(
            sorted(writs.d(r.amount) for r in rows),
            [Decimal("1283.33"), Decimal("1283.33"), Decimal("1283.34")],
        )
        doc.submit()

    def test_same_month_cumulative_and_monthly_fixed_not_repeated(self):
        writ = self.writ(writ_kind="alimony_fixed", monthly_amount=1000, total_debt=0)
        first = self.accrual()
        first.submit()
        second = self.accrual()
        self.assertEqual(self.held(second), 0)
        recalc_deductions(first)
        self.assertEqual(self.held(first), Decimal("1000.00"))
        self.assertIsNone(writs.remaining(writ))

    def test_priority_proportions_and_cent_boundaries(self):
        claims = [
            dict(
                name=str(i), amount=1000, cap=20, priority=5, received_date="2026-01-01"
            )
            for i in range(3)
        ]
        result = writs.allocate(100, claims)
        self.assertEqual(
            result,
            {"0": Decimal("16.67"), "1": Decimal("16.67"), "2": Decimal("16.66")},
        )
        claims[0].update(priority=2, cap=70)
        self.assertEqual(
            writs.allocate(100, claims), {"0": Decimal("70.00"), "1": 0, "2": 0}
        )
        claims[0].update(priority=3, cap=50, received_date="2026-01-01")
        claims[1].update(priority=3, received_date="2026-01-02")
        self.assertEqual(writs.allocate(100, claims)["0"], Decimal("50.00"))
        self.assertEqual(sum(writs.allocate("0.01", claims).values()), Decimal("0.01"))
        self.assertEqual(sum(writs.allocate(0, claims).values()), 0)

    def test_debt_report_payslip_accounting_and_cancel(self):
        from beeone_app.payroll.report.writ_deductions.writ_deductions import execute
        from beeone_app.payroll.report.payslip.payslip_data import register_rows

        writ = self.writ(total_debt=2000)
        doc = self.accrual()
        doc.submit()
        self.assertEqual(writs.remaining(writ), Decimal("460.00"))
        rows = execute(
            dict(organization=self.org, from_date="2026-03-01", to_date="2026-03-31")
        )[1]
        self.assertEqual(
            [(r["withheld"], r["remaining"]) for r in rows],
            [(Decimal("1540.00"), Decimal("460.00"))],
        )
        slip = register_rows(self.org, self.employee, "2026-03-01")["withheld"]
        self.assertEqual(
            [r["amount"] for r in slip if r.get("writ_of_execution") == writ.name],
            [1540],
        )
        entries = frappe.get_all(
            "Ledger Entry",
            filters={"registrar": doc.name, "rule_code": "ЗП-4"},
            fields=["account_dr", "account_cr", "subconto_cr_1", "amount"],
        )
        self.assertEqual(
            [
                (r.account_dr, r.account_cr, r.subconto_cr_1, writs.d(r.amount))
                for r in entries
            ],
            [("661", "6853", self.payee, Decimal("1540.00"))],
        )
        doc.cancel()
        self.assertEqual(writs.remaining(writ), Decimal("2000.00"))

    def test_payment_reservation_and_bank_mapping(self):
        from beeone_app.payroll.writ_payments import make_payment_order, validate_order
        from beeone_app.money.doctype.bank_payment.bank_payment import (
            make_from_payment_order,
        )

        writ = self.writ()
        doc = self.accrual()
        doc.submit()
        order = make_payment_order(writ.name, "2026-03-01")
        order.bank_account = self.payer
        self.assertEqual(writs.d(order.document_amount), Decimal("1540.00"))
        order.insert(ignore_permissions=True)
        order = frappe.get_doc(frappe.parse_json(order.as_json()))
        order.save(ignore_permissions=True)  # browser JSON dates preserve the reservation
        with self.assertRaises(frappe.ValidationError):
            make_payment_order(writ.name, "2026-03-01")
        with self.assertRaises(frappe.ValidationError):
            doc.cancel()
        payment = make_from_payment_order(order.name)
        self.assertEqual(
            (payment.operation_kind, payment.ledger_account, payment.counterparty),
            ("other_settlements", "6853", self.payee),
        )
        from beeone_app.tests.factories.inventory import put_record
        from frappe.beeone.registers.posting import Moment
        from datetime import timedelta

        put_record(
            "Cash Balance",
            "receipt",
            moment=Moment(
                frappe.utils.getdate("2026-01-01"),
                timedelta(0),
                frappe.utils.get_datetime("2026-01-01"),
                "",
            ),
            organization=self.org,
            cash_kind="bank",
            cash_account_type="Bank Account",
            cash_account=self.payer,
            currency="UAH",
            amount_currency=10000,
            amount=10000,
        )
        payment.reflect_in_ledger = 1
        payment.insert(ignore_permissions=True)
        payment.submit()
        entries = frappe.get_all(
            "Ledger Entry",
            filters={"registrar": payment.name},
            fields=["account_dr", "account_cr", "amount"],
        )
        self.assertEqual(
            [(r.account_dr, r.account_cr, writs.d(r.amount)) for r in entries],
            [("6853", "311", Decimal("1540.00"))],
        )
        order.reload()
        order.order_state = "rejected"
        with self.assertRaises(frappe.ValidationError):
            validate_order(order)

    def test_forged_rows_and_inactive_writs(self):
        writ = self.writ(date_to="2026-02-28")
        doc = self.accrual()
        self.assertEqual(self.held(doc), 0)
        doc.append(
            "deductions",
            dict(
                employee=self.employee,
                earning_kind=writs.KIND,
                writ_of_execution=writ.name,
                payee=self.payee,
                amount=200,
                base_amount=7700,
            ),
        )
        with self.assertRaises(frappe.ValidationError):
            writs.validate_rows(doc)

    def test_populated_postgres_migration_idempotent_conflicts_and_references(self):
        from beeone_app.patches.t2584_writs import execute

        self.assertEqual(frappe.db.db_type, "postgres")
        writ = self.writ()
        doc = self.accrual()
        snapshot = frappe.db.get_value(
            "Payroll Accrual Deduction",
            {"parent": doc.name, "writ_of_execution": writ.name},
            ["name", "amount", "payee", "writ_of_execution"],
        )
        execute()
        execute()
        self.assertEqual(
            frappe.db.get_value(
                "Payroll Accrual Deduction",
                snapshot[0],
                ["name", "amount", "payee", "writ_of_execution"],
            ),
            snapshot,
        )
        frappe.db.set_value("Earning Deduction Kind", writs.KIND, "is_predefined", 0)
        try:
            with self.assertRaisesRegex(frappe.ValidationError, "conflicting"):
                execute()
            self.assertEqual(
                frappe.db.get_value(
                    "Earning Deduction Kind", writs.KIND, "is_predefined"
                ),
                0,
            )
            self.assertEqual(
                frappe.db.get_value(
                    "Payroll Accrual Deduction", snapshot[0], "writ_of_execution"
                ),
                writ.name,
            )
        finally:
            frappe.db.set_value(
                "Earning Deduction Kind", writs.KIND, "is_predefined", 1
            )
