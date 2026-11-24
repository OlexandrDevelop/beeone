# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2267 AC3: ФЛ-1…3 (фінансова оренда), ОР-1…4 (операційна оренда) — posting → Дт / Кт, amounts, subconto;
«Відображати в бухобліку» off → none.

Source of truth: docs/бухоблік/проводки-документів.md («майно»), docs/майно/отримання-в-оренду.md,
docs/майно/повернення-з-оренди.md, docs/майно/нарахування-оренди.md, docs/майно/нарахування-за-фінансовою-орендою.md.
"""

import unittest

from hivefirm.tests.ledger.t2267_harness import by_code, codes, entries, make_doc, posting_case_class

PostingCase = posting_case_class()


class LeaseCase(PostingCase):
    def lease(self, organization=None, **values):
        from hivefirm.tests.factories.assets import make_lease_agreement

        organization = organization or self.payer
        values.setdefault("counterparty", self.supplier)
        values.setdefault("contract", self.contract(organization, self.supplier, "other"))
        return make_lease_agreement(organization=organization, **values)


class TestFinanceLeaseReceiptPostings(LeaseCase):
    def setUp(self):
        super().setUp()
        self.finance = self.lease(lease_kind="finance")
        self.asset = self.finance.asset

    def _doc(self, organization=None, lease=None, **values):
        data = {"operation_kind": "finance", "lease": (lease or self.finance).name, "amount": 10000, "vat_amount": 2000}
        data.update(values)
        return make_doc("Leased Asset Receipt", organization or self.payer, **data)

    def test_fl_1_asset_against_the_lease_liability(self):
        entry = by_code(entries(self._doc(vat_amount=0)))["ФЛ-1"]
        self.assertEntry(
            entry, "152", "531", 10000,
            dr__fixed_asset=self.asset, cr__counterparty=self.supplier, cr__contract=self.finance.contract,
        )

    # docs/бухоблік/проводки-документів.md, ФЛ-2: «644 (К; ДР = цей документ) … | 685 (К; Д) | `vat_amount`».
    # Actual: ValidationError «Document «Leased Asset Receipt» cannot be the subconto «Документи розрахунків з контрагентами»»
    # (the Subconto Kind settlement_document does not allow the DocType), so a payer cannot post a finance lease with VAT.
    @unittest.expectedFailure
    def test_fl_2_vat_of_the_lessor_to_644_for_a_payer(self):
        entry = by_code(entries(self._doc()))["ФЛ-2"]
        self.assertEntry(
            entry, "644", "685", 2000,
            dr__counterparty=self.supplier, cr__counterparty=self.supplier, cr__contract=self.finance.contract,
        )
        self.assertEqual(entry["subconto_dr"]["settlement_document"], ("Leased Asset Receipt", "LEA-T2267-1"), "ФЛ-2")

    def test_fl_2_vat_to_the_asset_for_a_non_payer(self):
        lease = self.lease(self.non_payer, lease_kind="finance")
        entry = by_code(entries(self._doc(self.non_payer, lease)))["ФЛ-2"]
        self.assertEntry(entry, "152", "685", 2000, dr__fixed_asset=lease.asset, cr__counterparty=self.supplier)

    def test_fl_2_not_without_vat(self):
        self.assertEqual(codes(entries(self._doc(vat_amount=0))), ["ФЛ-1"])

    def test_no_operating_entries_for_a_finance_lease(self):
        self.assertEqual(codes(entries(self._doc(vat_amount=0))), ["ФЛ-1"], "no ОР-1 for a finance lease")

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())


class TestLeaseInterestAccrualPostings(LeaseCase):
    def _doc(self):
        from hivefirm.tests.factories.finance import make_income_expense_item

        self.finance = self.lease(lease_kind="finance")
        self.interest_item = make_income_expense_item().name
        return make_doc("Lease Interest Accrual", self.payer, lease=self.finance.name, amount=350, income_expense_item=self.interest_item)

    def test_fl_3_interest_to_952_against_531(self):
        doc = self._doc()
        entry = by_code(entries(doc))["ФЛ-3"]
        self.assertEntry(
            entry, "952", "531", 350,
            dr__income_expense_item=self.interest_item, cr__counterparty=self.supplier, cr__contract=self.finance.contract,
        )

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())


class TestOperatingLeasePostings(LeaseCase):
    def setUp(self):
        super().setUp()
        self.operating = self.lease()

    # docs/бухоблік/проводки-документів.md, ОР-1: «01 (К = орендодавець) | — (позабалансова, одностороння) | `amount`».
    # Actual: ValidationError «contract: subconto is not defined on the account 01» — the rule gives 01 the contract of the
    # lease too, the chart gives 01 only «Контрагенти»; the receipt of an operating lease cannot be posted.
    @unittest.expectedFailure
    def test_or_1_receipt_one_sided_debit_01(self):
        doc = make_doc("Leased Asset Receipt", self.payer, operation_kind="operating", lease=self.operating.name, amount=12000)
        result = entries(doc)
        self.assertEqual(codes(result), ["ОР-1"])
        self.assertEntry(result[0], "01", None, 12000, dr__counterparty=self.supplier)

    # docs/бухоблік/проводки-документів.md, ОР-2: «— (позабалансова, одностороння) | 01 (К = орендодавець) | `amount`».
    # Actual: ValidationError «contract: subconto is not defined on the account 01» (as ОР-1).
    @unittest.expectedFailure
    def test_or_2_return_one_sided_credit_01(self):
        doc = make_doc("Leased Asset Return", self.payer, lease=self.operating.name, amount=12000)
        result = entries(doc)
        self.assertEqual(codes(result), ["ОР-2"])
        self.assertEntry(result[0], None, "01", 12000, cr__counterparty=self.supplier)

    def test_reflect_off_no_entries(self):
        self.assertSilent(make_doc("Leased Asset Receipt", self.payer, operation_kind="operating", lease=self.operating.name, amount=1))
        self.assertSilent(make_doc("Leased Asset Return", self.payer, lease=self.operating.name, amount=1))


class TestRentAccrualPostings(LeaseCase):
    def setUp(self):
        super().setUp()
        self.operating = self.lease(department=self.department)

    def _doc(self, organization=None, lease=None):
        lease = lease or self.operating
        row = {"lease": lease.name, "counterparty": lease.counterparty, "amount": 1200, "amount_net": 1000, "vat_amount": 200}
        return make_doc("Rent Accrual", organization or self.payer, leases=[row])

    # The contract of a lease is of the kind «Інше» (Lease Agreement takes no other): РО(розрахунки, Д) of a credit (the rent
    # owed) is 685 (docs/бухоблік/рахунки-обліку.md: «договір виду „Інше“ — 377 для дебіторської, 685 для кредиторської»).
    # docs/бухоблік/проводки-документів.md, ОР-3: «витрати статті `income_expense_item` договору (СДВ; П = `department` договору) |
    # РО(розрахунки, Д) (К; Д; ДР = цей документ) | `amount_net` (неплатник ПДВ — `amount`)»; ОР-4: «644 (К; ДР = цей документ) |
    # РО(розрахунки, Д) (К; Д) | `vat_amount`».
    # Actual: ValueError «No default account for settlements, contract kind 'other', sign None» — the rules ask
    # РО(розрахунки) without the sign of the balance, so a Rent Accrual cannot be posted.
    @unittest.expectedFailure
    def test_or_3_rent_net_of_vat_of_a_payer(self):
        entry = by_code(entries(self._doc()))["ОР-3"]
        self.assertEntry(
            entry, "92", "685", 1000,
            dr__income_expense_item=self.operating.income_expense_item, dr__department=self.department,
            cr__counterparty=self.supplier, cr__contract=self.operating.contract,
        )

    @unittest.expectedFailure
    def test_or_4_vat_of_the_lessor_of_a_payer(self):
        entry = by_code(entries(self._doc()))["ОР-4"]
        self.assertEntry(entry, "644", "685", 200, dr__counterparty=self.supplier, cr__counterparty=self.supplier, cr__contract=self.operating.contract)
        self.assertEqual(entry["subconto_dr"]["settlement_document"], ("Rent Accrual", "REN-T2267-1"), "ОР-4")

    @unittest.expectedFailure
    def test_or_3_whole_amount_and_no_or_4_for_a_non_payer(self):
        lease = self.lease(self.non_payer)
        result = by_code(entries(self._doc(self.non_payer, lease)))
        self.assertEntry(result["ОР-3"], "92", "685", 1200, cr__counterparty=self.supplier)
        self.assertNotIn("ОР-4", result)

    def test_reflect_off_no_entries(self):
        self.assertSilent(self._doc())
