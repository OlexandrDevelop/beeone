"""T-3091: the picker of «Переміщення запасів» takes the balance of the sending warehouse (warehouse_from),
not the sum over all warehouses (docs/склад/підбір-запасів.md)."""

import json

from beeone_app.inventory import picker, picker_api
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.company import make_business_unit, make_organization
from beeone_app.tests.factories.inventory import put_bin_stock, put_stock
from beeone_app.tests.factories.products import make_item


class TestPickerTransferWarehouse(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        self.org = make_organization().name
        self.office = make_business_unit(unit_type="warehouse").name
        self.main = make_business_unit(unit_type="warehouse").name
        self.tag = make_tag(8)
        self.item = make_item(item_name=f"Transferpicker {self.tag}").name
        for wh, qty in ((self.office, 4), (self.main, 10)):
            put_bin_stock(self.org, wh, self.item, qty)
            put_stock(self.org, wh, self.item, qty, amount=qty * 100)

    def doc(self, warehouse_from):
        return {"doctype": "Stock Transfer", "organization": self.org, "warehouse_from": warehouse_from,
                "warehouse_to": self.office if warehouse_from == self.main else self.main}

    def free(self, warehouse_from):
        ctx = picker_api.context("Stock Transfer", json.dumps(self.doc(warehouse_from)))
        self.assertEqual(ctx["params"]["warehouse"], warehouse_from)
        rows = picker_api.rows(json.dumps({**ctx["params"], "search": f"Transferpicker {self.tag}"}))["rows"]
        return {r["item"]: r for r in rows}[self.item]["free"]

    def test_sender_warehouse_is_taken_from_warehouse_from(self):
        self.assertEqual(picker.warehouse_of(self.doc(self.main)), self.main)

    def test_balance_differs_by_sender_warehouse(self):
        self.assertEqual(self.free(self.office), 4)
        self.assertEqual(self.free(self.main), 10)

    def test_other_documents_keep_their_warehouse(self):
        self.assertEqual(picker.warehouse_of({"warehouse": self.office}), self.office)
        self.assertEqual(picker.warehouse_of({"reserve_warehouse": self.main}), self.main)
