# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3042 AC3: «Розподіл матеріалів» — account 23 and the register «Незавершене виробництво» agree to the kopeck.

Source of truth: docs/бухоблік/проводки-документів.md (РЗ-1), docs/виробництво/розподіл-запасів.md;
П(С)БО 16 п. 16-17, Інструкція № 291 (рах. 23). The register splits every cost row by the shares (round per cost row, the
kopeck rest on the last product); РЗ-1 takes the sum of the same parts per product row.
"""

from decimal import Decimal

from beeone_app.manufacturing.doctype.material_allocation.material_allocation_movements import make_movements
from beeone_app.tests.ledger.t2267_harness import entries, make_doc, posting_case_class

PostingCase = posting_case_class()


class TestAllocationKopecks(PostingCase):
    def _doc(self):
        # 100.01 and 50.03 by 33.33 % / 33.33 % / 33.34 %
        return make_doc(
            "Material Allocation",
            self.payer,
            currency=self.currency,
            department=self.department,
            costs=[{"amount": 100.01, "cost_element": None}, {"amount": 50.03, "cost_element": None}],
            products=[
                {"item": self.item, "share_percent": 33.33},
                {"item": self.item, "share_percent": 33.33},
                {"item": self.item, "share_percent": 33.34},
            ],
        )

    def test_account_23_by_product_rows_equals_the_register(self):
        doc = self._doc()
        result = entries(doc)
        self.assertEqual([(e["account_dr"], e["account_cr"]) for e in result], [("23", "23")] * 3)
        posted = [Decimal(str(e["amount"])) for e in result]
        # cost 1: 33.33 + 33.33 + 33.35 (the rest); cost 2: 16.67 + 16.67 + 16.69 (the rest)
        self.assertEqual(posted, [Decimal("50.00"), Decimal("50.00"), Decimal("50.04")])
        self.assertEqual(sum(posted), Decimal("150.04"))
        # the register «Незавершене виробництво»: the receipt of every product row, kopeck for kopeck
        receipts = [Decimal(str(r["amount"])) for r in make_movements(doc)["Work In Progress"] if r["direction"] == "receipt"]
        self.assertEqual(sum(receipts[0::3]), posted[0])
        self.assertEqual(sum(receipts[1::3]), posted[1])
        self.assertEqual(sum(receipts[2::3]), posted[2])
        expenses = [Decimal(str(r["amount"])) for r in make_movements(doc)["Work In Progress"] if r["direction"] == "expense"]
        self.assertEqual(-sum(expenses), sum(posted))
