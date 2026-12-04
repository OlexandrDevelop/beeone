"""Annual declaration arithmetic from docs/звітність/декларація-майновий-стан.md."""
import frappe
from beeone_app.tests.factories.tax_reporting import make_tax_book_entry, make_budget_settlement_entry
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_beeone_settings, make_organization
from beeone_app.tax_reporting.report.property_income_return.property_income_return import execute


class TestPropertyIncome(HiveFirmTestCase):
    def test_documented_expenses_rates_and_prepaid_taxes(self):
        org = make_organization().name
        frappe.db.set_value("Organization", org, "vat_number", frappe.db.get_value("Organization", org, "edrpou") + "00")
        for kind, amount, proof in (("income", 1000, ""), ("expense", 300, "invoice"),
                                     ("expense", 200, ""), ("non_expense", 700, "ignored")):
            make_tax_book_entry( organization=org,
                entry_kind=kind, amount=amount, entry_date="2026-06-01", proof_document=proof)
        for kind, paid in (("pit", 150), ("military_levy", 10), ("ssc_self", 100)):
            make_budget_settlement_entry( organization=org,
                charge_kind=kind, paid=paid, accrued=0, tax_period="2026-01-01",
                date="2026-06-01")
        from beeone_app.company.tax_parameters import seed_single_tax_parameters
        seed_single_tax_parameters()
        rows = {r["line"]: r["value"] for r in execute(dict(organization=org, year=2026))[1]}
        self.assertEqual([rows[str(i)] for i in range(1, 12)],
                         [1000, 300, 100, 700, 18, 126, 5, 35, 150, -24, 25])
        self.assertEqual(rows["13"], 0)

    def test_expenses_cannot_create_negative_tax_base(self):
        org = make_organization().name
        frappe.db.set_value("Organization", org, "vat_number", frappe.db.get_value("Organization", org, "edrpou") + "00")
        make_tax_book_entry( organization=org,
            entry_kind="expense", amount=100, entry_date="2026-06-01", proof_document="invoice")
        from beeone_app.company.tax_parameters import seed_single_tax_parameters
        seed_single_tax_parameters()
        rows = {r["line"]: r["value"] for r in execute(dict(organization=org, year=2026))[1]}
        self.assertEqual((rows["4"], rows["6"], rows["8"], rows["13"]), (0, 0, 0, 100))

    def test_calendar_uses_actual_certificate_and_budget_amount(self):
        from beeone_app.tests.factories.tax_reporting import make_reporting_setting
        from beeone_app.tax_reporting.report.reporting_calendar.reporting_calendar import execute as calendar
        org = make_organization().name
        frappe.db.set_value("Organization", org, "vat_number", frappe.db.get_value("Organization", org, "edrpou") + "00")
        make_reporting_setting(organization=org, certificate_valid_from="2026-01-01",
                               certificate_valid_to="2026-12-15")
        make_budget_settlement_entry(organization=org, charge_kind="single_tax", accrued=150, paid=40,
                                     tax_period="2026-10-01", date="2026-11-01",
                                     payment_deadline="2026-12-10")
        filters = dict(organizations=[org], date_from="2026-12-01", date_to="2026-12-31", pending_only=0)
        certificates = calendar(dict(filters, kind="Certificates"))[1]
        self.assertEqual([str(r["certificate_valid_to"]) for r in certificates], ["2026-12-15"])
        payments = calendar(dict(filters, kind="Payments"))[1]
        self.assertEqual([r["amount_due"] for r in payments], [110])
        self.assertEqual(str(payments[0]["deadline"]), "2026-12-10")

    def test_ep_llc_cash_basis_vat_rate_and_quarter_payments(self):
        from beeone_app.tests.reports.dataset import make_report_policy
        from beeone_app.company.tax_parameters import seed_single_tax_parameters
        from beeone_app.tax_reporting.report.ep_llc_return.ep_llc_return import execute as ep_llc
        org = make_organization().name
        frappe.db.set_value("Organization", org, "vat_number", frappe.db.get_value("Organization", org, "edrpou") + "00")
        make_report_policy(organization=org, tax_system="simplified_3", vat_payer=1, single_tax_rate=3, vat_return_periodicity="quarter")
        seed_single_tax_parameters()
        for when, amount in (("2026-02-01", 1000), ("2026-05-01", 2000)):
            make_tax_book_entry(organization=org, entry_kind="income", amount=amount, date=when)
        make_budget_settlement_entry(organization=org, charge_kind="single_tax", accrued=0, paid=10,
                                     tax_period="2026-04-01", date="2026-05-01")
        rows = {r["line"]: r["value"] for r in ep_llc(dict(organization=org, year=2026, period_number=2))[1]}
        self.assertEqual([rows[str(i)] for i in range(1, 9)], [1, 3000, 1000, 2000, 3, 60, 10, 50])

    def test_calendar_matrix_is_idempotent_and_selects_vat_deadline(self):
        from beeone_app.tax_reporting.data.reporting_matrix import ensure_tax_rows
        from beeone_app.tests.reports.dataset import make_report_policy
        from beeone_app.tax_reporting.report.reporting_calendar.reporting_calendar import execute as calendar
        org = make_organization().name
        frappe.db.set_value("Organization", org, "vat_number", frappe.db.get_value("Organization", org, "edrpou") + "00")
        make_report_policy(organization=org, tax_system="general", vat_payer=1,
                           vat_return_periodicity="month")
        ensure_tax_rows()
        self.assertEqual(ensure_tax_rows(), 0)
        rows = calendar(dict(organizations=[org], date_from="2026-11-01", date_to="2026-11-30",
                             kind="Reports", pending_only=0))[1]
        vat = [r for r in rows if r.get("report_kind") == "vat_return"]
        self.assertEqual(len(vat), 1)
        self.assertEqual(str(vat[0]["deadline"]), "2026-11-20")
        self.assertEqual(vat[0]["status"], "not_created")

    def test_price_list_dated_dynamic_price_and_vat(self):
        from beeone_app.tests.factories.pricing import make_price_type, make_item_price
        from beeone_app.tests.factories.products import make_item, make_vat_rate
        from beeone_app.tests.factories.company import make_currency
        from beeone_app.pricing.report.price_list.price_list import execute as price_list
        currency = make_currency("UAH").name
        base = make_price_type(currency=currency, amount_includes_vat=1)
        dynamic = make_price_type(currency=currency, amount_includes_vat=0, is_dynamic=1,
                                  base_price_type=base.name, markup_percent=20)
        item = make_item(vat_rate=make_vat_rate().name)
        make_item_price(item=item.name, price_type=base.name, period="2026-01-01 00:00:00",
                        price=120, conversion_factor=2, uom=item.stock_uom)
        make_item_price(item=item.name, price_type=base.name, period="2026-12-01 00:00:00",
                        price=999, conversion_factor=1, uom=item.stock_uom)
        columns, rows = price_list(dict(price_types=[base.name, dynamic.name], on_date="2026-06-01",
                                        with_vat="without_vat", show_variants=0))
        row = next(r for r in rows if r["item"] == item.name)
        self.assertEqual((row["price_1"], row["price_2"]), (50, 60))
        # «one under another» by default: the prices are the parts of one column
        shown = [c["fieldname"] for c in columns] + [p["fieldname"] for c in columns for p in c.get("bo_stack") or []]
        self.assertIn("price_2", shown)

    def test_fiscal_report_detects_actual_mismatch(self):
        from beeone_app.tests.factories.retail import make_pos_shift, make_pos_register
        from beeone_app.tests.factories.pricing import make_price_type
        from beeone_app.tests.factories.company import make_currency, make_user
        from beeone_app.tax_reporting.report.retail_fiscal_report.retail_fiscal_report import execute as fiscal
        # a register needs retail; its contract factory takes a foreign settlement currency
        make_beeone_settings(use_retail=1, use_multi_currency=1)
        currency = make_currency("UAH").name
        price_type = make_price_type(currency=currency, for_sale=1)
        user = make_user(roles=["Касир"]).name
        from beeone_app.counterparties.data import retail_customer
        register = make_pos_register(price_type=price_type.name, retail_customer=retail_customer(),
                                     cashiers=[dict(user=user, can_close_shift=1)])
        shift = make_pos_shift(pos_register=register, posting_date="2026-06-01")
        frappe.db.set_value("POS Shift", shift.name, dict(sell_cash=120, sell_card=30,
                            return_cash=10, return_card=0, z_report_no="T2513-Z"))
        rows = fiscal(dict(organization=shift.organization, pos_register=shift.pos_register,
                           date_from="2026-06-01", date_to="2026-06-01", only_differences=1))[1]
        row = next(r for r in rows if r["shift"] == shift.name)
        self.assertEqual((row["sell_receipts"], row["return_receipts"], row["z_difference"]), (0, 0, 140))
        self.assertEqual((row["book_income"], row["book_difference"], row["summary_invoice_base"]), (0, -140, 0))

    def test_lead_source_counts_and_monthly_acquisition_cost(self):
        from beeone_app.tests.factories.crm import make_lead_source, make_lead
        from beeone_app.crm.report.lead_source_analysis.lead_source_analysis import execute as sources
        from beeone_app.tests.factories.payroll import make_employee
        responsible = make_employee().name
        # The HR projection is independent of this report fixture.
        frappe.db.set_value("Employee", responsible, "state", "working")
        source = make_lead_source(monthly_cost=100)
        for day in ("2026-05-01", "2026-06-01"):
            make_lead(source=source.name, created_on=day, main_email=f"{source.name}-{day}@example.test", responsible=responsible)
        rows = sources(dict(source=[source.name], date_from="2026-05-01", date_to="2026-06-30"))[1]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["leads"], rows[0]["converted"], rows[0]["acquisition_cost"], rows[0]["roi"]),
                         (2, 0, 200, -100))

    def test_production_report_reads_real_order_balances(self):
        from beeone_app.tests.factories.manufacturing import make_production_order
        from beeone_app.manufacturing.report.production_report.production_report import execute as production
        order = make_production_order(posting_date="2026-05-01", start_date="2026-05-01", finish_date="2026-05-10")
        order.submit()
        rows = production(dict(production_order=order.name, date_from="2026-05-01", date_to="2026-05-31"))[1]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["item"], rows[0]["ordered"], rows[0]["remaining"], rows[0]["produced"]),
                         (order.products[0].item, 1, 1, 0))
        self.assertEqual(rows[0]["overdue_days"], 21)
