# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3093: a 1C «Інше надходження» whose cash flow item is the default item of a registered extra kind (hook
`money_operation_kinds`) is imported with that kind; the reflect flags and the income item stay as imported from 1C.

Source of truth: docs/гроші/види-операцій-надходження-розширення.md (the import from 1C). The extra kind of the test has
the base `other` and the default item «Прибуток T-3093»; the posting of the document does not depend on the kind
(1500.00 UAH: Дт 301 Кт 7xx, T-3092).
"""

from unittest.mock import patch

import frappe

from beeone_app.migration.utp import doc_money
from beeone_app.money import operation_kinds
from beeone_app.tests.base import BeeOneTestCase

KIND = "test_other_receipt"


class TestImportExtraKind(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.money import make_cash_flow_item

        self.flow = make_cash_flow_item(title="Прибуток T-3093", direction="receipt").name
        self.other_flow = make_cash_flow_item(title="Інше T-3093", direction="receipt").name
        self.addCleanup(patch.stopall)
        kinds = [{"doctype": d, "value": KIND, "label": "x", "base": "other",
                  "defaults": lambda: {"cash_flow_item": self.flow, "reflect_in_ledger": 0}} for d in operation_kinds.DOCTYPES]
        patch.object(operation_kinds, "registered", lambda doctype: [k for k in kinds if k["doctype"] == doctype]).start()

    def test_item_of_the_kind_gives_the_kind(self):
        for doctype in operation_kinds.DOCTYPES:
            vals = {"operation_kind": "other", "cash_flow_item": self.flow, "reflect_in_management": 1, "reflect_in_ledger": 0,
                    "income_expense_item": "I-1"}
            self.assertEqual(doc_money.extra_kind(doctype, vals), KIND)
            # the values from 1C are not touched
            self.assertEqual((vals["reflect_in_management"], vals["reflect_in_ledger"], vals["income_expense_item"]), (1, 0, "I-1"))

    def test_other_item_or_other_kind_stays(self):
        self.assertEqual(doc_money.extra_kind("Cash Receipt", {"operation_kind": "other", "cash_flow_item": self.other_flow}), "other")
        self.assertEqual(doc_money.extra_kind("Bank Receipt", {"operation_kind": "other", "cash_flow_item": None}), "other")
        # «Інші розрахунки» and the party kinds are never replaced, even with the item of the kind
        for kind in ("other_settlements", "customer_payment", "supplier_refund"):
            self.assertEqual(doc_money.extra_kind("Cash Receipt", {"operation_kind": kind, "cash_flow_item": self.flow}), kind)

    def test_no_registration_gives_base(self):
        with patch.object(operation_kinds, "registered", lambda doctype: []):
            self.assertEqual(operation_kinds.kind_by_cash_flow_item("Cash Receipt", "other", self.flow), "other")
