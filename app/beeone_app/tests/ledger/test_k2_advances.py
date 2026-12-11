# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2817: the advances on the settlements accounts are not revalued (НП(С)БО 21 п. 8).

Since T-2717 the advances lie on 361/362/631/632 together with the debt, as in 1C. Scenario: March 2026, USD 40 → 42 on
31 March.

- К2 revalues the debt of the customer (362, debit) and to the supplier (632, credit), not the advance received (362, credit)
  or given (632, debit); a paid position with a hryvnia remainder is closed to zero;
- the accounts of К2 are the currency accounts of the chart of the monetary classes with the subaccounts of the user, not
  371 / 681 and not the accounts without the currency flag;
- the express check `advances_offset` finds a debt and an advance of one counterparty and contract on 361 / 631;
- the management step «Курсові різниці» closes the hryvnia remainder of a currency debt paid in full.
"""

from decimal import Decimal

import frappe

from beeone_app.ledger.closing import step_k2
from beeone_app.ledger.express_check import advances_offset
from beeone_app.ledger.install import (
    install_accounts_class12, install_accounts_class34, install_accounts_class56, install_accounts_class7, install_accounts_class9,
    install_subaccounts, install_subconto_kinds,
)
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.company import make_currency, make_currency_rate, make_organization
from beeone_app.tests.factories.ledger import make_ledger_account, make_ledger_entry

DAY = "2026-03-10"
PERIOD = "2026-03-01"
END = "2026-03-31"


def _settlement(side, counterparty, contract, document, doctype="Sales Shipment"):
    """The raw subconto fields of a settlements account side: counterparty, contract, settlement document."""
    return {
        f"subconto_{side}_kind_1": "counterparty", f"subconto_{side}_doctype_1": "Counterparty", f"subconto_{side}_1": counterparty,
        f"subconto_{side}_kind_2": "contract", f"subconto_{side}_doctype_2": "Counterparty Contract", f"subconto_{side}_2": contract,
        f"subconto_{side}_kind_3": "settlement_document", f"subconto_{side}_doctype_3": doctype, f"subconto_{side}_3": document,
    }


class TestK2Advances(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        install_subconto_kinds()
        for install in (install_accounts_class12, install_accounts_class34, install_accounts_class56, install_accounts_class7, install_accounts_class9):
            install()
        install_subaccounts()
        from beeone_app.company.settings import clear_settings_cache

        frappe.db.set_single_value("BeeOne Settings", "use_multi_currency", 1)
        clear_settings_cache()
        self.addCleanup(clear_settings_cache)
        self.org = make_organization().name
        self.usd = make_currency("USD").name
        make_currency_rate(currency=self.usd, rate_date=END, rate=42.0)
        self.customer, self.supplier = f"CP-C-{make_tag()}", f"CP-S-{make_tag()}"
        self.customer_contract, self.supplier_contract = f"CC-{make_tag()}", f"SC-{make_tag()}"

    def _entry(self, dr, cr, amount, currency_amount, dr_sub=None, cr_sub=None, currency_side=None, day=DAY):
        values = {**(dr_sub or {}), **(cr_sub or {})}
        for side in currency_side or (("dr",) if dr_sub else ()) + (("cr",) if cr_sub else ()):
            values[f"currency_{side}"] = self.usd
            values[f"currency_amount_{side}"] = currency_amount
        return make_ledger_entry(dr, cr, amount, self.org, day, **values)

    def _k2(self):
        rows = step_k2.build_entries(frappe._dict(organization=self.org, period=PERIOD))
        result = {}
        for row in rows:
            subconto = row.get("subconto_dr") or row.get("subconto_cr") or {}
            document = subconto.get("settlement_document")
            key = (row["account_dr"], row["account_cr"], document[1] if isinstance(document, tuple) else document)
            result[key] = Decimal(str(row["amount"]))
        return result

    def test_k2_revalues_the_debt_and_not_the_advance(self):
        customer = lambda side, doc, doctype="Sales Shipment": _settlement(side, self.customer, self.customer_contract, doc, doctype)  # noqa: E731
        supplier = lambda side, doc, doctype="Goods Receipt": _settlement(side, self.supplier, self.supplier_contract, doc, doctype)  # noqa: E731
        # debt of the customer 100 USD at 40, advance received 50 USD at 40
        self._entry("362", "702", 4000, 100, dr_sub=customer("dr", "SHIP-1"))
        self._entry("312", "362", 2000, 50, cr_sub=customer("cr", "PAY-1", "Bank Receipt"), currency_side=("dr", "cr"))
        # a debt paid in full in USD at another rate: 0 USD, −100 UAH
        self._entry("362", "702", 4000, 100, dr_sub=customer("dr", "SHIP-2"))
        self._entry("312", "362", 4100, 100, cr_sub=customer("cr", "SHIP-2"), currency_side=("dr", "cr"))
        # advance given to the supplier 100 USD at 40, debt to the supplier 50 USD at 40
        self._entry("632", "312", 4000, 100, dr_sub=supplier("dr", "PAY-2", "Bank Payment"), currency_side=("dr", "cr"))
        self._entry("281", "632", 2000, 50, cr_sub=supplier("cr", "RCPT-1"))

        entries = self._k2()

        self.assertEqual(entries.pop(("362", "714", "SHIP-1")), Decimal("200"))
        self.assertEqual(entries.pop(("362", "714", "SHIP-2")), Decimal("100"))
        self.assertEqual(entries.pop(("945", "632", "RCPT-1")), Decimal("100"))
        # the advances PAY-1 and PAY-2 are not revalued; 312 is 50 USD = 2100 at 42 already
        self.assertEqual(entries, {})

    def test_k2_accounts_by_currency_flag_with_user_subaccounts(self):
        sub = make_ledger_account(code="6859", parent_account="685", currency_accounting=1, account_kind="active_passive")
        plain = make_ledger_account(code="6858", parent_account="685", currency_accounting=0, account_kind="active_passive")
        deep_group = make_ledger_account(code="3729", parent_account="372", is_group=1, account_kind="active_passive")
        deep = make_ledger_account(code="37291", parent_account=deep_group.name, currency_accounting=1, account_kind="active_passive")

        accounts = step_k2._currency_accounts()

        for code in ("302", "312", "334", "362", "632", "3722", "502", "506", "602", "6852", sub.name, deep.name):
            self.assertIn(code, accounts)
        for code in ("371", "681", plain.name, deep_group.name, "301", "311", "361", "631", "685", "372"):
            self.assertNotIn(code, accounts)

        # a user subaccount is revalued; the advances given 371 are not; a loan of 602 goes to 744 / 974
        self._entry(sub.name, "702", 1000, 25, currency_side=("dr",))
        self._entry("371", "312", 400, 10, currency_side=("dr", "cr"))
        self._entry("312", "602", 4000, 100, currency_side=("dr", "cr"))
        entries = self._k2()
        self.assertEqual(entries.get((sub.name, "714", None)), Decimal("50"), entries)
        self.assertEqual(entries.get(("974", "602", None)), Decimal("200"))
        self.assertFalse([key for key in entries if "371" in key[:2]], entries)

    def test_express_check_finds_debt_and_advance_on_361_and_631(self):
        customer = lambda side, doc, doctype="Sales Shipment": _settlement(side, self.customer, self.customer_contract, doc, doctype)  # noqa: E731
        supplier = lambda side, doc, doctype="Goods Receipt": _settlement(side, self.supplier, self.supplier_contract, doc, doctype)  # noqa: E731
        other = f"CP-O-{make_tag()}"
        make_ledger_entry("361", "702", 1000, self.org, DAY, **customer("dr", "SHIP-1"))
        make_ledger_entry("311", "361", 300, self.org, DAY, **customer("cr", "PAY-1", "Bank Receipt"))
        make_ledger_entry("631", "311", 200, self.org, DAY, **supplier("dr", "PAY-2", "Bank Payment"))
        make_ledger_entry("281", "631", 500, self.org, DAY, **supplier("cr", "RCPT-1"))
        # only a debt: nothing to offset
        make_ledger_entry("361", "702", 700, self.org, DAY, **_settlement("dr", other, f"CC-{make_tag()}", "SHIP-9"))

        problems = advances_offset(self.org, PERIOD, END)

        messages = sorted(problem["message"] for problem in problems)
        self.assertEqual(len(messages), 2, messages)
        self.assertTrue(any(self.customer in m and "361" in m and "1 000,00" in m and "300,00" in m for m in messages), messages)
        self.assertTrue(any(self.supplier in m and "631" in m and "500,00" in m and "200,00" in m for m in messages), messages)
        self.assertFalse(any(other in m for m in messages), messages)
        self.assertEqual({problem["document"] for problem in problems}, {"361", "631"})


class TestManagementExchangeClosesPaidPositions(BeeOneTestCase):
    def test_hryvnia_remainder_of_a_paid_currency_debt_is_closed(self):
        from datetime import date, datetime, timedelta

        from frappe.beeone.registers.posting import Moment

        from beeone_app.company.settings import clear_settings_cache
        from beeone_app.tests.factories.closing import make_june_sale, make_month_closing_doc
        from beeone_app.tests.factories.counterparties import make_counterparty_contract
        from beeone_app.tests.factories.inventory import put_record

        shipment = make_june_sale()
        frappe.db.set_single_value("BeeOne Settings", "use_multi_currency", 1)
        clear_settings_cache()
        usd = make_currency("USD").name
        make_currency_rate(currency=usd, rate_date="2026-06-30", rate=41.0)
        contract = make_counterparty_contract(organization=shipment.organization, settlement_currency=usd)
        moment = Moment(date(2026, 6, 2), timedelta(0), datetime(2026, 6, 2), "AAC")
        common = {"organization": shipment.organization, "counterparty": contract.counterparty, "contract": contract.name,
                  "settlement_type": "debt"}
        # debt 100 USD at 40, paid 100 USD at 41: 0 USD, −100 UAH
        put_record("Customer Settlements", "receipt", moment=moment, amount_currency=100, amount=4000, **common)
        put_record("Customer Settlements", "expense", moment=moment, amount_currency=100, amount=4100, **common)

        closing = make_month_closing_doc(shipment.organization)
        closing.submit()
        closing.reload()

        self.assertEqual({row.step: row.step_state for row in closing.steps}["exchange_differences"], "done")
        rows = frappe.get_all(
            "Customer Settlements", {"registrar_type": "Month Closing", "registrar": closing.name, "contract": contract.name},
            ["amount", "amount_currency", "settlement_type"],
        )
        self.assertEqual([(row.amount, row.amount_currency, row.settlement_type) for row in rows], [(100, 0, "debt")])
        balance = frappe.db.sql(
            "select sum(amount), sum(amount_currency) from `tabCustomer Settlements` where contract = %s", contract.name
        )[0]
        self.assertEqual((balance[0], balance[1]), (0, 0))
