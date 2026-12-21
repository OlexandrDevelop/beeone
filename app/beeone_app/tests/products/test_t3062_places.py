# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3062: «Одиниця місць» (`places_uom`) of Item and «Одиниця місць» / «Кількість місць» in the «Запаси» rows of the
Purchase Receipt and the Sales Shipment, their print and the transfer from 1C UTP.

Source of truth: docs/номенклатура/номенклатура.md (`places_uom`), docs/продажі/видаткова-накладна.md, docs/закупівлі/надходження.md,
docs/інтеграції/перенесення-з-1с.md. Example: an item in «шт», a box is 12 шт; 25 шт are 3 places (ceil(25 / 12), the last box
is not full but is a place). The places are a document attribute (as in 1C UTP, `КоличествоМест`): registers and postings stay
in the base unit (П(С)БО 9 п. 16–17), so places change neither quantity nor cost.
"""

from types import SimpleNamespace
from unittest.mock import patch

import frappe

from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.products import make_item, make_item_uom


def _item_with_box(factor=12):
    item = make_item()
    box = make_item_uom(item=item.name, conversion_factor=factor)
    item.places_uom = box.name
    item.save(ignore_permissions=True)
    return item, box


class TestPlacesUnitOfItem(BeeOneTestCase):
    module = "Products"

    def test_packing_of_the_item_is_chosen(self):
        from beeone_app.products.platform import get_places_unit

        item, box = _item_with_box(12)
        self.assertEqual(get_places_unit(item.name), {"uom": box.name, "conversion_factor": 12.0})

    def test_empty_unit_gives_none(self):
        from beeone_app.products.platform import get_places_unit

        self.assertIsNone(get_places_unit(make_item().name))

    def test_packing_of_another_item_is_refused(self):
        item = make_item()
        other_box = make_item_uom(item=make_item().name, conversion_factor=6)
        item.places_uom = other_box.name
        with self.assertRaises(frappe.ValidationError):
            item.save(ignore_permissions=True)

    def test_disabled_packing_is_refused(self):
        item, box = _item_with_box(12)
        frappe.db.set_value("Item UOM", box.name, "disabled", 1)
        item = frappe.get_doc("Item", item.name)
        item.places_uom = box.name
        with self.assertRaises(frappe.ValidationError):
            item.validate_document_and_report_uom()

    def test_count_rounds_up(self):
        from beeone_app.products.platform import count_places

        self.assertEqual(count_places(25, 1, 12), 3)  # 25 pcs, 12 per box
        self.assertEqual(count_places(24, 1, 12), 2)
        self.assertEqual(count_places(2, 12, 12), 2)  # 2 boxes of the document unit
        self.assertEqual(count_places(2, 12, 48), 1)  # 24 pcs, a pallet of 48
        self.assertEqual(count_places(0.1 * 3, 1, 0.1), 3)  # no float artefacts: 0.30000000000000004 / 0.1
        self.assertEqual(count_places(5, 1, 0), 0)


class TestPlacesInRows(BeeOneTestCase):
    """AC1: «Кількість місць» is counted from the factor of the places unit and can be corrected."""

    module = "Purchases"

    def test_purchase_receipt_row(self):
        from beeone_app.purchases import form_common as common
        from beeone_app.purchases.doctype.purchase_receipt import purchase_receipt_form as form

        item, box = _item_with_box(12)
        doc = frappe.get_doc({"doctype": "Purchase Receipt", "vat_taxation": "not_taxable"})
        row = doc.append("inventory", {"item": item.name})
        with patch.object(form.pricing, "price_for_row", return_value=(10.0, None)):
            common.item_defaults(doc, row)
        self.assertEqual((row.qty, row.places_uom, row.places_qty), (1, box.name, 1))

        row.qty = 25
        form.on_change_qty(doc, row)
        self.assertEqual(row.places_qty, 3)  # ceil(25 / 12)

        row.places_qty = 4  # the user corrects it by hand: it is kept until the quantity changes
        self.assertEqual(row.places_qty, 4)
        row.qty = 36
        form.on_change_qty(doc, row)
        self.assertEqual(row.places_qty, 3)

    def test_purchase_receipt_row_in_document_unit(self):
        """2 boxes in the document unit, a place is a pallet of 48 pcs: 24 pcs → 1 place."""
        from beeone_app.purchases import form_common as common
        from beeone_app.purchases.doctype.purchase_receipt import purchase_receipt_form as form

        item, box = _item_with_box(12)
        pallet = make_item_uom(item=item.name, conversion_factor=48)
        item.document_uom, item.places_uom = box.name, pallet.name
        item.save(ignore_permissions=True)
        doc = frappe.get_doc({"doctype": "Purchase Receipt", "vat_taxation": "not_taxable"})
        row = doc.append("inventory", {"item": item.name})
        with patch.object(form.pricing, "price_for_row", return_value=(10.0, None)):
            common.item_defaults(doc, row)
        row.qty = 2
        form.on_change_qty(doc, row)
        self.assertEqual((row.conversion_factor, row.places_uom, row.places_qty), (12, pallet.name, 1))
        row.qty = 5  # 60 pcs
        form.on_change_qty(doc, row)
        self.assertEqual(row.places_qty, 2)

    def test_item_without_places_unit_leaves_the_fields_empty(self):
        from beeone_app.purchases import form_common as common
        from beeone_app.purchases.doctype.purchase_receipt import purchase_receipt_form as form

        item = make_item()
        doc = frappe.get_doc({"doctype": "Purchase Receipt", "vat_taxation": "not_taxable"})
        row = doc.append("inventory", {"item": item.name})
        with patch.object(form.pricing, "price_for_row", return_value=(10.0, None)):
            common.item_defaults(doc, row)
        self.assertFalse(row.places_uom)
        self.assertEqual(row.places_qty, 0)

    def test_sales_shipment_row(self):
        from beeone_app.sales.doctype.sales_shipment import sales_shipment_items_form as items
        from beeone_app.sales.doctype.sales_shipment import sales_shipment_lines_form as lines

        item, box = _item_with_box(12)
        doc = frappe.get_doc({"doctype": "Sales Shipment"})
        row = doc.append("inventory", {"item": item.name})
        with patch.object(items.pricing, "price_for_row", return_value=(10.0, None)):
            items.fill_row_by_item(doc, row)
        self.assertEqual((row.qty, row.places_uom, row.places_qty), (1, box.name, 1))
        row.qty = 25
        with patch.object(lines, "_apply_auto_discounts"):
            lines.on_change_qty(doc, row)
        self.assertEqual(row.places_qty, 3)
        row.places_qty = 5  # corrected by hand
        with patch.object(lines, "_apply_auto_discounts"):
            lines.on_change_places_uom(doc, row)  # the places unit is chosen again: recounted
        self.assertEqual(row.places_qty, 3)

    def test_sales_shipment_places_unit_changed(self):
        from beeone_app.sales.doctype.sales_shipment import sales_shipment_lines_form as lines

        item, box = _item_with_box(12)
        crate = make_item_uom(item=item.name, conversion_factor=5)
        doc = frappe.get_doc({"doctype": "Sales Shipment"})
        row = doc.append("inventory", {"item": item.name, "qty": 25, "conversion_factor": 1, "places_uom": crate.name})
        lines.on_change_places_uom(doc, row)
        self.assertEqual(row.places_qty, 5)  # 25 / 5

    def test_posting_and_reversal_ignore_places(self):
        """Receipt 25 pcs at 10 with 3 places: the stock is +25 pcs / 250; cancelling reverses it to zero."""
        from beeone_app.tests.factories.closing import _enable_accounting, ensure_closing_data
        from beeone_app.tests.factories.company import make_accounting_policy, make_business_unit, make_organization
        from beeone_app.tests.factories.products import make_vat_rate
        from beeone_app.tests.factories.purchases import make_purchase_receipt

        ensure_closing_data()
        organization = make_organization().name
        _enable_accounting(organization)
        make_accounting_policy(organization=organization, cost_method="fifo")
        warehouse = make_business_unit(unit_type="warehouse").name
        no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or make_vat_rate(vat_kind="not_object", rate=0).name
        item, box = _item_with_box(12)
        row = {
            "item": item.name, "qty": 25, "uom_doctype": "UOM", "uom": item.stock_uom, "conversion_factor": 1, "price": 10,
            "amount": 250, "vat_rate": no_vat, "vat_amount": 0, "total": 250, "places_uom": box.name, "places_qty": 3,
        }
        receipt = make_purchase_receipt(organization=organization, warehouse=warehouse, inventory=[row], vat_taxation="not_taxable")
        receipt.submit()
        receipt.reload()
        self.assertEqual((receipt.inventory[0].places_uom, receipt.inventory[0].places_qty), (box.name, 3))

        def stock():
            qty = sum(r.qty for r in frappe.get_all("Stock In Warehouses", {"registrar_type": "Purchase Receipt", "registrar": receipt.name}, ["qty"]))
            amount = sum(r.amount for r in frappe.get_all("Stock", {"registrar_type": "Purchase Receipt", "registrar": receipt.name}, ["amount"]))
            return qty, amount

        self.assertEqual(stock(), (25, 250))
        receipt.cancel()
        self.assertEqual(stock(), (0, 0))


class TestPlacesInPrints(BeeOneTestCase):
    """AC2: the delivery note and the ТТН print the places in the rows and in the total when they are filled."""

    module = "Sales"

    def _shipment(self, places):
        from beeone_app.tests.factories.products import make_vat_rate
        from beeone_app.tests.factories.sales import make_sales_shipment

        no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or make_vat_rate(vat_kind="not_object", rate=0).name
        item, box = _item_with_box(12)
        rows = []
        for qty, count in places:
            row = {
                "item": item.name, "stock_owner": "own", "qty": qty, "uom_doctype": "UOM", "uom": item.stock_uom,
                "conversion_factor": 1, "price": 10, "amount": qty * 10, "vat_rate": no_vat, "vat_amount": 0, "total": qty * 10,
            }
            if count:
                row.update({"places_uom": box.name, "places_qty": count})
            rows.append(row)
        return make_sales_shipment(rows=rows), box

    def test_delivery_note_with_places(self):
        from beeone_app.sales.print_format.sales_shipment.context import build_context

        shipment, box = self._shipment([(25, 3), (12, 1)])
        context = build_context(shipment)
        self.assertTrue(context["has_places"])
        self.assertEqual([r["places_qty"] for r in context["rows"]], [3, 1])
        self.assertEqual(context["rows"][0]["places_uom"], frappe.db.get_value("Item UOM", box.name, "uom_name") or box.name)
        self.assertEqual(context["places_total"], 4)

    def test_delivery_note_without_places(self):
        from beeone_app.sales.print_format.sales_shipment.context import build_context

        shipment, _box = self._shipment([(25, 0)])
        context = build_context(shipment)
        self.assertFalse(context["has_places"])
        self.assertEqual(context["places_total"], 0)

    def test_ttn_prints_places_in_the_column_and_total(self):
        from beeone_app.inventory.storekeeper_prints import number_in_words_whole, ttn_parts

        shipment, _box = self._shipment([(25, 3), (12, 1)])
        parts = dict(ttn_parts(shipment)[:1])
        rows = [p[1] for p in ttn_parts(shipment) if p[0] == "Строка"]
        self.assertEqual([r["Количество"] for r in rows], [3, 1])
        total = next(p[1] for p in ttn_parts(shipment) if p[0] == "Всего")
        self.assertEqual(total["ИтогоКоличество"], 4)
        self.assertEqual(parts["Шапка"]["КоличествоМестПрописью"], number_in_words_whole(4))

    def test_ttn_without_places_prints_quantity_as_before(self):
        from beeone_app.inventory.storekeeper_prints import ttn_parts

        shipment, _box = self._shipment([(25, 0)])
        rows = [p[1] for p in ttn_parts(shipment) if p[0] == "Строка"]
        self.assertEqual([r["Количество"] for r in rows], [25])

    def test_skladska_with_places_uses_the_template_with_places(self):
        from beeone_app.inventory.storekeeper_prints import skladska_parts

        shipment, box = self._shipment([(25, 3), (12, 1)])  # one item, one price: one grouped row of 37 pcs, 4 places
        parts = skladska_parts(shipment)
        names = [p[0] for p in parts]
        self.assertIn("ШапкаТаблицыМест", names)
        self.assertNotIn("ШапкаТаблицы", names)
        row = next(p[1] for p in parts if p[0] == "СтрокаМест")
        self.assertEqual((row["Количество"], row["КоличествоМест"]), (37, 4))
        self.assertTrue(row["ЕдиницаМест"])

    def test_skladska_without_places_is_unchanged(self):
        from beeone_app.inventory.storekeeper_prints import skladska_parts

        shipment, _box = self._shipment([(25, 0)])
        names = [p[0] for p in skladska_parts(shipment)]
        self.assertIn("ШапкаТаблицы", names)
        self.assertIn("Строка", names)
        self.assertNotIn("СтрокаМест", names)


class _Map:
    def __init__(self, data):
        self.data = data

    def target(self, v):
        return self.data.get(v["ref"]) if isinstance(v, dict) and "ref" in v else None

    def get(self, v, doctype=None):
        hit = self.target(v)
        return hit[1] if hit and (doctype is None or hit[0] == doctype) else None


class TestTransferFromUtp(BeeOneTestCase):
    """AC3: ЕдиницаХраненияОстатков / ЕдиницаДляОтчетов / ЕдиницаИзмеренияМест of the item and КоличествоМест of the rows."""

    module = "Products"

    def _ctx(self, records, mapping):
        pkg = SimpleNamespace(all=lambda name: records)
        return SimpleNamespace(
            pkg=pkg, changed=None, as_is=False, map=_Map(mapping), stats={},
            ref=lambda v, doctype=None: _Map(mapping).get(v, doctype) if v else None,
            count=lambda *a, **k: None, log=lambda *a, **k: (_ for _ in ()).throw(AssertionError(a)),
        )

    def test_item_units(self):
        from beeone_app.migration.utp import catalogs

        item = make_item()
        box = make_item_uom(item=item.name, conversion_factor=12)
        pallet = make_item_uom(item=item.name, conversion_factor=48)
        record = {
            "Ссылка": {"type": "Справочник.Номенклатура", "ref": "n1"},
            "ЕдиницаХраненияОстатков": {"type": "Справочник.ЕдиницыИзмерения", "ref": "u-box"},
            "ЕдиницаДляОтчетов": {"type": "Справочник.ЕдиницыИзмерения", "ref": "u-base"},  # the base unit: stays empty
            "ЕдиницаИзмеренияМест": {"type": "Справочник.ЕдиницыИзмерения", "ref": "u-pallet"},
        }
        mapping = {
            "n1": ("Item", item.name), "u-box": ("Item UOM", box.name), "u-base": ("UOM", item.stock_uom),
            "u-pallet": ("Item UOM", pallet.name),
        }
        catalogs.item_units(self._ctx([record], mapping))
        values = frappe.db.get_value("Item", item.name, ["document_uom", "report_uom", "places_uom"], as_dict=True)
        self.assertEqual((values.document_uom, values.report_uom, values.places_uom), (box.name, None, pallet.name))

    def test_unit_of_another_item_is_not_taken(self):
        from beeone_app.migration.utp import catalogs

        item = make_item()
        foreign = make_item_uom(item=make_item().name, conversion_factor=6)
        ctx = self._ctx([], {"u": ("Item UOM", foreign.name)})
        self.assertIsNone(catalogs.item_packing(ctx, {"type": "x", "ref": "u"}, item.name))
        self.assertIsNone(catalogs.item_packing(ctx, None, item.name))

    def test_row_places(self):
        from beeone_app.migration.utp.documents import places_fields

        item, box = _item_with_box(12)
        crate = make_item_uom(item=item.name, conversion_factor=5)
        mapping = {"u-crate": ("Item UOM", crate.name)}
        ctx = self._ctx([], mapping)
        unit = {"type": "Справочник.ЕдиницыИзмерения", "ref": "u-crate"}

        vals = {"item": item.name}
        places_fields(ctx, {"КоличествоМест": 5, "ЕдиницаИзмеренияМест": unit}, vals)
        self.assertEqual((vals["places_uom"], vals["places_qty"]), (crate.name, 5))

        vals = {"item": item.name}  # no unit in the row: the places unit of the item
        places_fields(ctx, {"КоличествоМест": 3}, vals)
        self.assertEqual((vals["places_uom"], vals["places_qty"]), (box.name, 3))

        vals = {"item": item.name}  # no places in the row
        places_fields(ctx, {"КоличествоМест": 0}, vals)
        self.assertNotIn("places_qty", vals)

        vals = {"item": make_item().name}  # no unit anywhere
        places_fields(ctx, {"КоличествоМест": 3}, vals)
        self.assertNotIn("places_qty", vals)
