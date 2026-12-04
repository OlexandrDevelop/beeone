# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Контрагенти» (counterparties/page/counterparty_catalog): the tree counts the counterparties of the subgroups, each side
of the settlements nets its debt with its advance, the flags filter, the card lists the contracts and the documents."""

import frappe

from beeone_app.counterparties.page.counterparty_catalog import counterparty_catalog as cc
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_organization
from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
from beeone_app.tests.factories.inventory import put_record


class TestCounterpartyCatalog(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.organization = make_organization().name
        self.group = make_counterparty(is_group=1, is_customer=0).name
        self.sub = make_counterparty(is_group=1, is_customer=0, parent_counterparty=self.group).name
        self.customer = make_counterparty(parent_counterparty=self.sub).name
        # the main phone is kept from the contact information; the list reads the stored value
        frappe.db.set_value("Counterparty", self.customer, "main_phone", "+380501112233")
        self.supplier = make_counterparty(parent_counterparty=self.group, is_customer=0, is_supplier=1).name
        self.marked = make_counterparty(parent_counterparty=self.group, deletion_mark=1).name
        self.contract = make_counterparty_contract(
            counterparty=self.customer, organization=self.organization, contract_kind="with_customer", credit_limit=1000
        ).name
        dims = {"organization": self.organization, "counterparty": self.customer, "contract": self.contract}
        put_record("Customer Settlements", "receipt", settlement_type="debt", amount=500, **dims)
        put_record("Customer Settlements", "receipt", settlement_type="advance", amount=200, **dims)
        supplier_contract = make_counterparty_contract(
            counterparty=self.supplier, organization=self.organization, contract_kind="with_supplier"
        ).name
        put_record(
            "Supplier Settlements", "receipt", settlement_type="debt", amount=300,
            organization=self.organization, counterparty=self.supplier, contract=supplier_contract,
        )

    def rows(self, **params):
        return {r["name"]: r for r in cc.get_rows({"group": self.group, **params})["rows"]}

    def test_tree_counts_the_subgroups(self):
        groups = {g["name"]: g for g in cc.tree()["groups"]}
        self.assertEqual(groups[self.group]["count"], 2)
        self.assertEqual(groups[self.sub]["count"], 1)

    def test_rows_without_groups_and_marked(self):
        self.assertEqual(set(self.rows()), {self.customer, self.supplier})

    def test_each_side_nets_its_debt_with_its_advance(self):
        rows = self.rows()
        customer, supplier = rows[self.customer], rows[self.supplier]
        self.assertEqual((customer["receivable"], customer["payable"], customer["balance"]), (300, 0, 300))
        self.assertEqual((supplier["receivable"], supplier["payable"], supplier["balance"]), (0, 300, -300))

    def test_flags(self):
        self.assertEqual(set(self.rows(flags=["owes_us"])), {self.customer})
        self.assertEqual(set(self.rows(flags=["we_owe"])), {self.supplier})
        self.assertEqual(set(self.rows(flags=["suppliers"])), {self.supplier})
        self.assertEqual(set(self.rows(flags=["no_phone"])), {self.supplier})

    def test_search_by_phone(self):
        self.assertEqual(set(self.rows(search="501112233")), {self.customer})

    def test_card_contracts_limit_and_documents(self):
        card = cc.get_card(self.customer)
        self.assertEqual([(k["name"], k["balance"]) for k in card["contracts"]], [(self.contract, 300)])
        self.assertEqual(card["credit_limit"], 1000)
        self.assertEqual(sorted(d["amount"] for d in card["documents"]), [-200, 500])
