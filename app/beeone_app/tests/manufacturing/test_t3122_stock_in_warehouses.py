# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3122: Production and Processor Report write «Запаси на складах» next to «Запаси» for a warehouse without bins.

Source of truth: docs/склад/регістр-запаси-на-складах.md («Хто пише»), docs/виробництво/виробництво.md,
docs/виробництво/звіт-переробника.md («Рухи по регістрах»).

Before the fix a production of 5 sets from 5 pieces of material changed «Запаси» (-5 / +5) and left «Запаси на складах»
untouched when the rows had no bin, so the accounting and the warehouse balance of the item drifted apart by 5
(the check «Перевірка товарних залишків»: «Розбіжність облікового і складського залишку»).
"""

import frappe

from beeone_app.manufacturing.doctype.production import production_movements as movements
from beeone_app.tests.base import BeeOneTestCase


class TestProductionStockInWarehouses(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        from beeone_app.tests.factories.company import make_business_unit
        from beeone_app.tests.factories.products import make_item

        self.material, self.product = make_item(), make_item()
        self.warehouse = make_business_unit(unit_type="warehouse").name

    def _production(self, **values):
        doc = frappe.new_doc("Production")
        doc.update({"organization": "ORG", "operation_kind": "assembly", "source_warehouse": self.warehouse,
            "target_warehouse": self.warehouse, **values})
        doc.append("materials", {"item": self.material.name, "qty": 5, "uom": self.material.stock_uom,
            "conversion_factor": 1, "bin": values.get("material_bin")})
        doc.append("products", {"item": self.product.name, "qty": 5, "uom": self.product.stock_uom,
            "conversion_factor": 1, "bin": values.get("product_bin")})
        return doc

    def test_rows_without_a_bin_are_written_with_an_empty_bin(self):
        rows = movements.in_warehouses_rows(self._production())
        self.assertEqual(
            [(r["item"], r["warehouse"], r["bin"], r["qty"], r["direction"]) for r in rows],
            [(self.material.name, self.warehouse, None, -5.0, "expense"),
             (self.product.name, self.warehouse, None, 5.0, "receipt")],
        )

    def test_net_effect_equals_the_stock_register(self):
        doc = self._production()
        physical = {r["item"]: r["qty"] for r in movements.in_warehouses_rows(doc)}
        self.assertEqual(physical, {self.material.name: -5.0, self.product.name: 5.0})

    def test_order_warehouse_gets_no_physical_rows(self):
        frappe.db.set_value("Business Unit", self.warehouse, "use_order_scheme", 1)
        self.assertEqual(movements.in_warehouses_rows(self._production()), [])

    def test_the_bin_of_a_row_is_kept(self):
        from beeone_app.tests.factories.inventory import make_storage_bin

        bin_ = make_storage_bin().name
        rows = movements.in_warehouses_rows(self._production(material_bin=bin_))
        self.assertEqual([(r["item"], r["bin"]) for r in rows],
            [(self.material.name, bin_), (self.product.name, None)])
