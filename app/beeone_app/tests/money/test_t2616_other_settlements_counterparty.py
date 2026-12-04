# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2616: the kind «Інші розрахунки з контрагентами» (`other_settlements`) keeps `counterparty` at save, and the posted
document has the counterparty as the subconto К of `ledger_account` in ІР-1 / ІР-2.

Source of truth: docs/гроші/надходження-на-рахунок.md, надходження-в-касу.md, видаток-з-каси.md, списання-з-рахунку.md
(«Види операцій»: `other_settlements` → `counterparty`, `ledger_account`, `other_contract`), docs/бухоблік/проводки-документів.md
(ІР-1: Дт 311 / 301 Кт `ledger_account` (К = `counterparty`; Д = `other_contract`); ІР-2 — the reverse).
Real PostgreSQL documents: insert (validate → clear_foreign_fields), submit, the Ledger Entry rows.
"""

import frappe

from beeone_app.tests.base import HiveFirmTestCase

ACCOUNT = "6851"  # 685 is a group; its subaccount in UAH (T-2557)
AMOUNT = 900


class TestOtherSettlementsCounterparty(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.ledger.resolver import clear_account_cache
        from beeone_app.tests.factories.company import make_bank_account, make_cash_box, make_currency, make_organization
        from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
        from beeone_app.tests.factories.ledger import make_ledger_policy
        from beeone_app.tests.factories.money import make_cash_flow_item

        clear_account_cache()
        self.addCleanup(clear_settings_cache)
        self.currency = make_currency("UAH").name
        self.org = make_organization().name
        make_ledger_policy(organization=self.org, period="2026-01-01")
        for key, value in {
            "accounting_start_date": "2026-01-01",
            "accounting_currency": self.currency,
            "default_organization": self.org,
        }.items():
            frappe.db.set_single_value("BeeOne Settings", key, value)
        clear_settings_cache()
        # a counterparty that is neither a customer nor a supplier: the kind does not need the flags
        self.counterparty = make_counterparty(counterparty_kind="legal_entity").name
        self.contract = make_counterparty_contract(
            counterparty=self.counterparty, organization=self.org, contract_kind="other", settlement_currency=self.currency,
        ).name
        self.bank = make_bank_account(owner=self.org, currency=self.currency).name
        self.box = make_cash_box(organization=self.org, currency=self.currency).name
        self.receipt_flow = make_cash_flow_item(title="Надходження T-2616", direction="receipt").name
        self.payment_flow = make_cash_flow_item(title="Виплата T-2616", direction="payment").name

    def document(self, doctype, **values):
        data = {
            "doctype": doctype,
            "posting_date": "2026-03-25",
            "posting_time": "10:00:00",
            "operation_kind": "other_settlements",
            "organization": self.org,
            "currency": self.currency,
            "exchange_rate": 1,
            "exchange_multiplicity": 1,
            "counterparty": self.counterparty,
            "ledger_account": ACCOUNT,
            "other_contract": self.contract,
            "document_amount": AMOUNT,
            "reflect_in_ledger": 1,
        }
        data.update(values)
        doc = frappe.get_doc(data).insert(ignore_permissions=True)
        doc.submit()
        return doc

    def assert_kept_and_posted(self, doc, code, money_account, side):
        """`counterparty` survives the save; the entry of `code` has it (and the contract) on the side of ACCOUNT."""
        self.assertEqual(frappe.db.get_value(doc.doctype, doc.name, "counterparty"), self.counterparty)
        rows = frappe.get_all(
            "Ledger Entry",
            filters={"registrar": doc.name},
            fields=["account_dr", "account_cr", "subconto_dr_1", "subconto_dr_2", "subconto_cr_1", "subconto_cr_2", "amount"],
        )
        self.assertEqual(len(rows), 1, rows)
        row = rows[0]
        other = "cr" if side == "receipt" else "dr"
        money = "dr" if side == "receipt" else "cr"
        self.assertEqual(row[f"account_{money}"], money_account)
        self.assertEqual(row[f"account_{other}"], ACCOUNT)
        self.assertEqual(row[f"subconto_{other}_1"], self.counterparty, f"{code}: К = counterparty")
        self.assertEqual(row[f"subconto_{other}_2"], self.contract, f"{code}: Д = other_contract")
        self.assertEqual(float(row.amount), AMOUNT)

    # ------------------------------------------------------------ AC1: Bank Receipt, ІР-1

    def test_bank_receipt_keeps_counterparty_ir_1(self):
        doc = self.document("Bank Receipt", bank_account=self.bank, cash_flow_item=self.receipt_flow)
        self.assert_kept_and_posted(doc, "ІР-1", "311", "receipt")

    # ------------------------------------------------------------ AC2: the same kind of the other money documents

    def test_bank_payment_keeps_counterparty_ir_2(self):
        doc = self.document("Bank Payment", bank_account=self.bank, cash_flow_item=self.payment_flow, payment_purpose="Повернення позики T-2616")
        self.assert_kept_and_posted(doc, "ІР-2", "311", "payment")

    def test_cash_receipt_keeps_counterparty_ir_1(self):
        doc = self.document("Cash Receipt", cash_box=self.box, cash_flow_item=self.receipt_flow, accepted_from="Іваненко І. І.")
        self.assert_kept_and_posted(doc, "ІР-1", "301", "receipt")

    def test_cash_payment_keeps_counterparty_ir_2(self):
        doc = self.document("Cash Payment", cash_box=self.box, cash_flow_item=self.payment_flow, issued_to="Іваненко І. І.")
        self.assert_kept_and_posted(doc, "ІР-2", "301", "payment")

    def test_other_kinds_still_clear_counterparty(self):
        """The fix adds the kind only: «Інше» still clears the counterparty silently."""
        from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item

        doc = frappe.get_doc({
            "doctype": "Bank Receipt", "posting_date": "2026-03-25", "posting_time": "10:00:00", "operation_kind": "other",
            "organization": self.org, "bank_account": self.bank, "currency": self.currency, "exchange_rate": 1,
            "exchange_multiplicity": 1, "counterparty": self.counterparty, "cash_flow_item": self.receipt_flow,
            "income_expense_item": make_income_expense_item(item_kind="income").name, "business_line": make_business_line().name,
            "document_amount": AMOUNT,
        }).insert(ignore_permissions=True)
        self.assertIsNone(frappe.db.get_value("Bank Receipt", doc.name, "counterparty"))
