# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2824 (аудит 2026-12-11): buying and selling of currency through 334, the loans and the finance lease.

Source of truth: docs/бухоблік/проводки-документів.md (СР-5, СР-6, СР-6б, СР-6в, НР-7, НР-7б, НР-7в, ФЛ-3, ПКО-5, ВКО-6),
docs/бухоблік/закриття-періоду.md (К2, К2б), docs/майно/отримання-в-оренду.md, docs/майно/нарахування-за-фінансовою-орендою.md.

- СР-6 / СР-6б / СР-6в: Дт 334 Кт 311 / 312, Дт 311 / 312 Кт 334 (both at the NBU rate), the difference of the commercial rate
  to 711 / 942; 334 has no balance after the operation, neither in the hryvnia nor in the currency;
- НР-7 / НР-7б / НР-7в: the same for the sale registered by the receipt of the proceeds;
- СР-5, ПКО-5, ВКО-6: cash in a foreign currency goes through 334;
- К2: 684 is a currency account, the differences of the loans of any account (50, 60, 61, 684, 685 under the contract of a loan)
  go to 744 / 974; К2б carries the current portion of the long-term loans and of the finance lease to 611 / 612;
- ФЛ-3: the interest of a finance lease is Дт 952 Кт 684, accrued monthly; the VAT of the receipt is on the value of the object.
"""

from decimal import Decimal

import frappe

from beeone_app.ledger.closing import step_k2
from beeone_app.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, make_real, posting_case_class

PostingCase = posting_case_class()
DAY = "2026-11-10"


def _net_334(result) -> tuple:
    """(hryvnia, currency) debit minus credit of 334 over the entries."""
    amount, currency = Decimal(0), Decimal(0)
    for entry in result:
        for side, sign in (("dr", 1), ("cr", -1)):
            if entry.get(f"account_{side}") == "334":
                amount += sign * Decimal(str(entry["amount"]))
                currency += sign * Decimal(str(entry.get(f"currency_amount_{side}") or 0))
    return amount, currency


class ExchangeCase(PostingCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.company import make_bank_account, make_currency, make_currency_rate
        from beeone_app.tests.factories.money import make_cash_flow_item

        frappe.db.set_single_value("BeeOne Settings", "use_multi_currency", 1)
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)
        self.usd = make_currency("USD").name
        make_currency_rate(currency=self.usd, rate_date=DAY, rate=41.0)
        self.bank = make_bank_account(owner=self.payer).name
        self.usd_bank = make_bank_account(owner=self.payer, currency=self.usd).name
        self.flow = make_cash_flow_item(direction="payment").name


class TestCurrencyExchangeThrough334(ExchangeCase):
    def _payment(self, **values):
        data = {
            "operation_kind": "currency_exchange",
            "currency": self.currency,
            "bank_account": self.bank,
            "currency_account": self.usd_bank,
            "cash_flow_item": self.flow,
            "document_amount": 4100,
            "exchange_rate": 1,
            "exchange_multiplicity": 1,
        }
        data.update(values)
        return make_doc("Bank Payment", self.payer, **data)

    def _received(self, currency, amount_currency, amount):
        return {"Cash Balance": [{"direction": "receipt", "currency": currency, "amount_currency": amount_currency, "amount": amount}]}

    def test_sr_6_buy_goes_311_334_312_and_334_is_empty(self):
        result = entries(self._payment(), self._received(self.usd, 100, 4100))
        by = by_code(result)
        self.assertEntry(by["СР-6"], "334", "311", 4100, dr__cash_flow_item=self.flow, cr__bank_account=self.bank)
        self.assertEntry(by["СР-6б"], "312", "334", 4100, dr__bank_account=self.usd_bank)
        self.assertEqual((by["СР-6б"]["currency_dr"], Decimal(str(by["СР-6б"]["currency_amount_dr"]))), (self.usd, 100))
        self.assertNotIn("СР-6в", by, "the NBU rate equals the rate of the deal: no difference")
        self.assertEqual(_net_334(result), (0, 0))

    def test_sr_6_sale_above_nbu_rate_gain_to_711(self):
        doc = self._payment(currency=self.usd, document_amount=100, exchange_rate=42.0)
        result = entries(doc, self._received(self.currency, 4200, 4200))
        by = by_code(result)
        # the sold 100 USD at the NBU rate 41, the proceeds 4200 at the rate of the deal 42
        self.assertEntry(by["СР-6"], "334", "312", 4100)
        self.assertEqual((by["СР-6"]["currency_dr"], by["СР-6"]["currency_cr"]), (self.usd, self.usd))
        self.assertEntry(by["СР-6б"], "311", "334", 4200)
        self.assertEqual(by["СР-6б"]["currency_cr"], self.usd, "334 is credited in the currency sold")
        self.assertEntry(by["СР-6в"], "334", "711", 100)
        self.assertEqual(_net_334(result), (0, 0))

    def test_sr_6_sale_below_nbu_rate_loss_to_942(self):
        doc = self._payment(currency=self.usd, document_amount=100, exchange_rate=40.0)
        result = entries(doc, self._received(self.currency, 4000, 4000))
        by = by_code(result)
        self.assertEntry(by["СР-6в"], "942", "334", 100)
        self.assertEqual(_net_334(result), (0, 0))

    def test_sr_6_not_without_the_receipt(self):
        self.assertEqual(entries(self._payment(), {"Cash Balance": []}), [])

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._payment(), self._received(self.usd, 100, 4100))


class TestCurrencySaleReceipt(ExchangeCase):
    def _receipt(self, **values):
        data = {
            "operation_kind": "currency_sale",
            "currency": self.currency,
            "bank_account": self.bank,
            "currency_account": self.usd_bank,
            "currency_amount": 100,
            "cash_flow_item": self.flow,
            "document_amount": 4200,
            "exchange_rate": 1,
            "exchange_multiplicity": 1,
        }
        data.update(values)
        return make_doc("Bank Receipt", self.payer, **data)

    def test_nr_7_sale_closes_334_and_the_difference_is_a_gain(self):
        result = entries(self._receipt())
        by = by_code(result)
        self.assertEntry(by["НР-7"], "311", "334", 4200)
        self.assertEqual(by["НР-7"]["currency_cr"], self.usd)
        self.assertEntry(by["НР-7б"], "334", "312", 4100, cr__bank_account=self.usd_bank)
        self.assertEntry(by["НР-7в"], "334", "711", 100)
        self.assertEqual(_net_334(result), (0, 0))

    def test_nr_7_without_the_currency_account_is_the_old_entry(self):
        result = entries(self._receipt(currency_account=None, currency_amount=0, document_amount=500))
        self.assertEqual(codes(result), ["НР-7"])
        self.assertEntry(result[0], "311", "334", 500)


class TestCashInForeignCurrencyThrough334(ExchangeCase):
    def test_cash_receipt_from_bank_and_cash_payment_to_bank(self):
        from beeone_app.tests.factories.company import make_cash_box

        box = make_cash_box(organization=self.payer).name
        data = {"currency": self.usd, "cash_box": box, "cash_flow_item": self.flow, "document_amount": 100, "exchange_rate": 41.0, "exchange_multiplicity": 1}
        receipt = by_code(entries(make_doc("Cash Receipt", self.payer, operation_kind="from_bank", **data)))["ПКО-5"]
        self.assertEntry(receipt, "302", "334", 4100)
        self.assertEqual((receipt["currency_cr"], Decimal(str(receipt["currency_amount_cr"]))), (self.usd, 100))
        payment = by_code(entries(make_doc("Cash Payment", self.payer, operation_kind="to_bank", **data)))["ВКО-6"]
        self.assertEntry(payment, "334", "302", 4100)
        self.assertEqual((payment["currency_dr"], Decimal(str(payment["currency_amount_dr"]))), (self.usd, 100))

    def test_cash_withdrawal_from_a_currency_account(self):
        doc = make_real(
            "Bank Payment", self.payer, operation_kind="cash_withdrawal", currency=self.usd, bank_account=self.usd_bank,
            cash_flow_item=self.flow, document_amount=100, exchange_rate=41.0, exchange_multiplicity=1,
        )
        entry = by_code(entries(doc))["СР-5"]
        self.assertEntry(entry, "334", "312", 4100)
        self.assertEqual((entry["currency_dr"], Decimal(str(entry["currency_amount_dr"]))), (self.usd, 100))

    def test_hryvnia_cash_stays_on_333(self):
        doc = make_real(
            "Bank Payment", self.payer, operation_kind="cash_withdrawal", currency=self.currency, bank_account=self.bank,
            cash_flow_item=self.flow, document_amount=700,
        )
        self.assertEntry(by_code(entries(doc))["СР-5"], "333", "311", 700)


class TestLoanAccountOfTheOldRules(PostingCase):
    def test_nr_6_and_sr_7_follow_the_loan_of_the_contract(self):
        from beeone_app.tests.factories.company import make_bank_account
        from beeone_app.tests.factories.money import make_cash_flow_item, make_loan

        loan = make_loan(loan_kind="loan", term_kind="short_term", lender=self.supplier, contract=self.contract(self.payer, self.supplier, "other"))
        bank = make_bank_account(owner=self.payer).name
        flow = make_cash_flow_item(direction="receipt").name
        data = dict(currency=self.currency, bank_account=bank, cash_flow_item=flow, counterparty=self.supplier, loan_contract=loan.contract, document_amount=500)
        receipt = by_code(entries(make_doc("Bank Receipt", self.payer, operation_kind="loan_received", **data)))["НР-6"]
        self.assertEqual((receipt["account_dr"], receipt["account_cr"]), ("311", "6851"))
        payment = by_code(entries(make_real("Bank Payment", self.payer, operation_kind="loan_repayment", **data)))["СР-7"]
        self.assertEqual((payment["account_dr"], payment["account_cr"]), ("6851", "311"))

    def test_without_a_loan_of_the_contract_a_bank_credit_601(self):
        from beeone_app.ledger.postings import common as c

        self.assertEqual(c.loan_account(self.supplier_contract, False), "601")
        self.assertEqual(c.loan_account(None, True), "602")


class TestFinanceLease(PostingCase):
    def _lease(self, **values):
        from beeone_app.tests.factories.assets import make_lease_agreement

        return make_lease_agreement(
            organization=self.payer, counterparty=self.supplier, contract=self.contract(self.payer, self.supplier, "other"),
            lease_kind="finance", **values,
        )

    def test_fl_3_interest_to_684_against_the_lessor(self):
        from beeone_app.tests.factories.finance import make_income_expense_item

        lease = self._lease()
        item = make_income_expense_item().name
        doc = make_doc("Lease Interest Accrual", self.payer, lease=lease.name, amount=350, income_expense_item=item)
        entry = by_code(entries(doc))["ФЛ-3"]
        self.assertEntry(entry, "952", "684", 350, cr__counterparty=self.supplier, cr__contract=lease.contract)

    def test_vat_of_the_receipt_is_on_the_value_of_the_object_without_interest(self):
        from beeone_app.assets.doctype.leased_asset_receipt.leased_asset_receipt_form import lease_values

        lease = self._lease(
            schedule=[{"payment_date": "2026-07-01", "amount": 6000}, {"payment_date": "2027-01-01", "amount": 6000}],
            discount_rate=10,
        )
        lease.reload()
        total = sum(row.amount for row in lease.schedule)
        values = lease_values(lease.name)
        rate = frappe.db.get_value("VAT Rate", lease.vat_rate, "rate")
        self.assertEqual(values["amount"], lease.recognised_value)
        self.assertEqual(values["vat_amount"], round(lease.recognised_value * rate / 100, 2))
        self.assertLess(values["vat_amount"], round(total * rate / 100, 2), "the interest is outside the base of VAT")

    def test_interest_is_accrued_monthly_and_the_sum_is_the_interest_of_the_schedule(self):
        from unittest import mock

        from beeone_app.assets.doctype.lease_interest_accrual import lease_interest_accrual_form as form

        rows = [frappe._dict(payment_date="2026-04-15", interest=300.0), frappe._dict(payment_date="2026-07-15", interest=200.0)]
        with mock.patch.object(form, "schedule_rows", return_value=rows), mock.patch.object(frappe.db, "get_value", return_value="2026-01-15"):
            schedule = form.accrual_schedule("L-1")
        dates = [str(day) for day, _amount in schedule]
        self.assertEqual(dates, ["2026-01-31", "2026-02-28", "2026-03-31", "2026-04-15", "2026-04-30", "2026-05-31", "2026-06-30", "2026-07-15"])
        self.assertEqual(round(sum(amount for day, amount in schedule if str(day) <= "2026-04-15"), 2), 300.0)
        self.assertEqual(round(sum(amount for _day, amount in schedule), 2), 500.0)
        self.assertTrue(all(amount > 0 for _day, amount in schedule))


# ---------------------------------------------------------------- К2, К2б


class TestK2Loans(PostingCase):
    END = "2026-03-31"
    PERIOD = "2026-03-01"

    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.company import make_currency, make_currency_rate

        frappe.db.set_single_value("BeeOne Settings", "use_multi_currency", 1)
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)
        self.usd = make_currency("USD").name
        make_currency_rate(currency=self.usd, rate_date=self.END, rate=42.0)
        self.doc = frappe._dict(organization=self.payer, period=self.PERIOD)

    def _entry(self, dr, cr, amount, currency_amount, side, contract, counterparty=None):
        from beeone_app.tests.factories.ledger import make_ledger_entry

        values = {
            f"subconto_{side}_kind_1": "counterparty", f"subconto_{side}_doctype_1": "Counterparty", f"subconto_{side}_1": counterparty or self.supplier,
            f"subconto_{side}_kind_2": "contract", f"subconto_{side}_doctype_2": "Counterparty Contract", f"subconto_{side}_2": contract,
            f"currency_{side}": self.usd, f"currency_amount_{side}": currency_amount,
        }
        return make_ledger_entry(dr, cr, amount, self.payer, "2026-03-10", **values)

    def _k2(self):
        return {(row["account_dr"], row["account_cr"]): Decimal(str(row["amount"])) for row in step_k2.build_entries(self.doc)}

    def test_684_is_a_currency_account_and_its_difference_goes_to_744_974(self):
        self.assertTrue(frappe.db.get_value("Ledger Account", "684", "currency_accounting"))
        self.assertIn("684", step_k2._currency_accounts())
        # interest 100 USD at 40 → 42: a loss on the liability
        self._entry("951", "684", 4000, 100, "cr", self.supplier_contract)
        self.assertEqual(self._k2(), {("974", "684"): Decimal("200")})

    def test_685_of_the_contract_of_a_loan_goes_to_744_974_and_another_one_to_714_945(self):
        from beeone_app.tests.factories.money import make_loan

        loan = make_loan(loan_kind="loan", term_kind="short_term", lender=self.supplier, contract=self.supplier_contract)
        other = self.contract(self.payer, self.supplier, "other")
        self._entry("311", "6852", 4000, 100, "cr", loan.contract)
        self._entry("311", "6852", 2000, 50, "cr", other)
        found = self._k2()
        losses = {key: value for key, value in found.items() if key[0] in ("974", "945")}
        self.assertEqual(sorted(losses.items()), [(("945", "6852"), Decimal("100")), (("974", "6852"), Decimal("200"))])

    def test_k2b_carries_the_current_portion_of_a_long_term_loan_when_it_ends_within_a_year(self):
        from beeone_app.tests.factories.money import make_loan

        loan = make_loan(
            loan_kind="bank_credit", term_kind="long_term", lender=self.supplier, contract=self.supplier_contract, end_date="2027-02-28",
        )
        self.assertEqual(loan.ledger_account, "501")
        from beeone_app.tests.factories.ledger import make_ledger_entry

        values = {
            "subconto_cr_kind_1": "counterparty", "subconto_cr_doctype_1": "Counterparty", "subconto_cr_1": self.supplier,
            "subconto_cr_kind_2": "contract", "subconto_cr_doctype_2": "Counterparty Contract", "subconto_cr_2": loan.contract,
        }
        make_ledger_entry("311", "501", 100000, self.payer, "2026-03-10", **values)
        transfers = step_k2.build_transfers(self.doc)
        self.assertEqual([(t["account_dr"], t["account_cr"], t["amount"], t["rule_code"]) for t in transfers], [("501", "611", Decimal("100000"), "К2б")])

    def test_k2b_leaves_a_loan_that_ends_later_than_in_a_year(self):
        from beeone_app.tests.factories.ledger import make_ledger_entry
        from beeone_app.tests.factories.money import make_loan

        loan = make_loan(loan_kind="bank_credit", term_kind="long_term", lender=self.supplier, contract=self.supplier_contract, end_date="2028-02-28")
        values = {
            "subconto_cr_kind_1": "counterparty", "subconto_cr_doctype_1": "Counterparty", "subconto_cr_1": self.supplier,
            "subconto_cr_kind_2": "contract", "subconto_cr_doctype_2": "Counterparty Contract", "subconto_cr_2": loan.contract,
        }
        make_ledger_entry("311", "501", 100000, self.payer, "2026-03-10", **values)
        self.assertEqual(step_k2.build_transfers(self.doc), [])


    def _own(self, closing):
        rows = frappe.get_all(
            "Ledger Entry",
            {"registrar_type": "Ledger Period Closing", "registrar": closing.name},
            ["account_dr", "account_cr", "amount", "rule_code"],
            order_by="line_no",
        )
        return sorted((r.rule_code, r.account_dr, r.account_cr, Decimal(str(r.amount))) for r in rows)

    def test_the_step_carries_the_foreign_current_portion_revalues_it_and_a_second_run_replaces(self):
        from beeone_app.tests.factories.money import make_loan

        closing = frappe.get_doc({"doctype": "Ledger Period Closing", "organization": self.payer, "period": self.PERIOD}).insert(
            ignore_permissions=True
        )
        from beeone_app.tests.factories.counterparties import make_counterparty_contract

        contract = make_counterparty_contract(
            counterparty=self.supplier, organization=self.payer, contract_kind="other", settlement_currency=self.usd
        ).name
        loan = make_loan(loan_kind="bank_credit", term_kind="long_term", lender=self.supplier, contract=contract, end_date="2027-01-31")
        self.assertEqual(loan.ledger_account, "502")
        self._entry("312", "502", 4000, 100, "cr", loan.contract)
        step_k2.run_k2(closing)
        first = self._own(closing)
        # the whole 100 USD (4000 UAH) is carried to 612; К2 revalues 612 at 42: 4200 − 4000 = 200
        self.assertEqual(first, [("К2", "974", "612", Decimal("200")), ("К2б", "502", "612", Decimal("4000"))])
        step_k2.run_k2(closing)
        self.assertEqual(self._own(closing), first, "a repeated run replaces the entries")


class TestPatchInterestCurrencyAccount(PostingCase):
    def test_the_patch_sets_the_flag_keeps_the_entries_and_is_idempotent(self):
        from beeone_app.patches import t2824_interest_currency_account as patch
        from beeone_app.tests.factories.ledger import make_ledger_entry

        entry = make_ledger_entry("951", "684", 123, self.payer, "2026-03-10")
        frappe.db.set_value("Ledger Account", "684", "currency_accounting", 0)
        for _run in range(2):
            patch.execute()
            self.assertEqual(frappe.db.get_value("Ledger Account", "684", "currency_accounting"), 1)
            self.assertEqual(frappe.db.get_value("Ledger Entry", entry.name, ["account_cr", "amount"]), ("684", 123))
