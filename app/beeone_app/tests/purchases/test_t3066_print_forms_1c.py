# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3066: print forms of the purchase and warehouse documents as in 1C UTP 1.2.76.1
(docs/компанія/друковані-форми-1с.md).

Each form prints a demo document without an error, the HTML holds the texts of the 1C template with the sums of the
document, and every form is in the print menu under its 1C name.
"""

import frappe

from beeone_app.company.printing import list_formats, main_format
from beeone_app.onec_forms import build, onec_form
from beeone_app.onec_forms.common import template
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import enable_options, make_business_unit, make_organization
from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item
from beeone_app.tests.factories.inventory import make_stock_count, make_stock_transfer
from beeone_app.tests.factories.pricing import make_item_price, make_price_type
from beeone_app.tests.factories.products import make_item, make_item_barcode, make_vat_rate
from beeone_app.tests.factories.purchases import (
    _order_row,
    make_purchase_receipt,
    make_supplier_order,
    make_supplier_return,
)

MENU = {
    "Purchase Receipt": ["Прибуткова накладна (1С)", "Цінники на товари (Прибуткова накладна) (1С)",
        "Етикетки (Прибуткова накладна) (1С)", "Список серійних номерів (Прибуткова накладна) (1С)",
        "Бланк товарного наповнення (Прибуткова накладна) (1С)",
        "Надходження на роздрібні склади в цінах АТТ (Прибуткова накладна) (1С)"],
    "Supplier Order": ["Замовлення постачальнику (1С)", "Замовлення постачальнику (за даними постачальника) (1С)",
        "Замовлення постачальнику (з урахуванням коригувань) (1С)"],
    "Supplier Return": ["Повернення постачальнику (1С)", "Список серійних номерів (Повернення постачальнику) (1С)",
        "Видаток з роздрібних складів в цінах АТТ (Повернення постачальнику) (1С)"],
    "Stock Transfer": ["Переміщення товарів (1С)", "1-ТН (Товарно-транспортна накладна) (Переміщення товарів) (1С)",
        "Бланк товарного наповнення, склад відправник (Переміщення товарів) (1С)",
        "Бланк товарного наповнення, склад одержувач (Переміщення товарів) (1С)",
        "Цінники на товари (Переміщення товарів) (1С)", "Етикетки (Переміщення товарів) (1С)"],
    "Stock Write-off": ["Списання товарів (1С)"],
    "Stock Surplus": ["Оприбуткування товарів (1С)", "Цінники на товари (Оприбуткування товарів) (1С)",
        "Етикетки (Оприбуткування товарів) (1С)", "Список серійних номерів (Оприбуткування товарів) (1С)"],
    "Stock Count": ["Акт інвентаризації товарів на складі (1С)", "Інвентаризаційний опис (М-21) (1С)"],
}


def _no_vat_item(**values):
    no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or make_vat_rate(vat_kind="not_object", rate=0).name
    return make_item(vat_rate=no_vat, **values)


def _row(item, qty=3, price=100, **extra):
    return {"item": item.name, "qty": qty, "uom_doctype": "UOM", "uom": item.stock_uom, "conversion_factor": 1,
        "price": price, "amount": qty * price, "vat_rate": item.vat_rate, "vat_amount": 0, "total": qty * price, **extra}


class TestT3066PrintForms1C(BeeOneTestCase):
    def _areas_exist(self, doc, form):
        name, parts, _page = build(doc, form)
        tpl = template(name)
        for part in parts:
            if isinstance(part, (tuple, list)):
                self.assertIn(part[0], tpl.areas, f"{form}: {part[0]}")

    # -------------------------------------------------- the menu
    def test_every_form_is_in_the_menu_under_its_1c_name(self):
        for doctype, names in MENU.items():
            with self.subTest(doctype=doctype):
                formats = list_formats(doctype)
                for name in names:
                    self.assertIn(name, formats)
                    self.assertEqual(frappe.db.get_value("Print Format", name, "disabled"), 0)
                # the main form of the document opens first
                self.assertEqual(main_format(doctype), names[0])

    def test_print_formats_call_registered_forms(self):
        from beeone_app.onec_forms import forms, renderers

        for names in MENU.values():
            for name in names:
                html = frappe.db.get_value("Print Format", name, "html")
                form = html.split('"')[1]
                self.assertIn(form, {**forms(), **renderers()}, name)

    # -------------------------------------------------- Purchase Receipt
    def _receipt(self, **values):
        item = _no_vat_item()
        return make_purchase_receipt(inventory=[_row(item)], **values), item

    def test_receipt_serial_list(self):
        enable_options("use_serial_numbers")
        item = _no_vat_item(use_serial_numbers=1)
        doc = make_purchase_receipt(inventory=[_row(item, qty=2)])
        for i in (1, 2):
            doc.append("serial_numbers", {"inventory_row": 1, "serial_text": f"SN-T3066-{i}"})
        self._areas_exist(doc, "serial_list_stock")
        html = onec_form(doc, "serial_list_stock")
        self.assertIn("Список серійних номерів", html)
        self.assertIn("Номенклатура / серійний номер", html)
        self.assertIn(item.item_name, html)
        self.assertIn("SN-T3066-1", html)
        self.assertIn("SN-T3066-2", html)
        parts = build(doc, "serial_list_stock")[1]
        self.assertEqual([p[0] for p in parts],
            ["Заголовок", "ТабШапка", "ТабНоменклатура", "ТабСерийныйНомер", "ТабСерийныйНомер", "ТабПодвал"])
        self.assertEqual(parts[2][1]["Количество"], 2)

    def test_receipt_blank(self):
        doc, item = self._receipt()
        self._areas_exist(doc, "blank")
        html = onec_form(doc, "blank")
        self.assertIn("Найменування товару", html)
        self.assertIn("Місце зберігання", html)
        self.assertIn("Вільний залишок", html)
        self.assertIn("Загальна вага товарів:", html)
        self.assertIn(item.item_name, html)
        self.assertIn("Прибуткова накладна", html)
        row = [p[1] for p in build(doc, "blank")[1] if p[0] == "Список"][0]
        self.assertEqual((row["НомерСтроки"], row["ЗначениеДопПоля_0"]), (1, 3))

    def _retail(self, make, **values):
        price_type = make_price_type()
        unit = make_business_unit(unit_type="retail_store", retail_price_type=price_type.name)
        item = _no_vat_item()
        make_item_price(price_type=price_type.name, item=item.name, price=150, period="2026-06-01 00:00:00")
        return make(inventory=[_row(item, qty=2)], warehouse=unit.name, **values), item

    def test_receipt_att_income(self):
        doc, item = self._retail(make_purchase_receipt)
        self._areas_exist(doc, "purchase_receipt_att_income")
        html = onec_form(doc, "purchase_receipt_att_income")
        self.assertIn("Сума продажна", html)
        self.assertIn("Всього прийнято 1 найменувань, на суму 300,00", html)  # 2 × 150
        self.assertIn("Прийняв", html)
        self.assertIn("Триста гривень", html)

    def test_supplier_return_att_expense(self):
        doc, item = self._retail(make_supplier_return)
        self._areas_exist(doc, "supplier_return_att_expense")
        html = onec_form(doc, "supplier_return_att_expense")
        self.assertIn("Всього відпущено 1 найменувань, на суму 300,00", html)
        self.assertIn("Відпустив", html)

    def test_att_without_retail_warehouse_gives_the_1c_message(self):
        self.assertIn("надходження на жоден роздрібний склад", onec_form(self._receipt()[0], "purchase_receipt_att_income"))
        self.assertIn("видаток з жодного роздрібного складу", onec_form(make_supplier_return(), "supplier_return_att_expense"))

    def test_supplier_return_serial_list_has_no_serial_rows(self):
        doc = make_supplier_return()
        html = onec_form(doc, "serial_list_stock")
        self.assertIn("Список серійних номерів", html)
        self.assertEqual([p[0] for p in build(doc, "serial_list_stock")[1]], ["Заголовок", "ТабШапка", "ТабПодвал"])

    # -------------------------------------------------- Цінники / Етикетки
    def _tag_doc(self, make):
        price_type = make_price_type()
        unit = make_business_unit(unit_type="retail_store", retail_price_type=price_type.name)
        items = [_no_vat_item() for _ in range(6)]
        make_item_price(price_type=price_type.name, item=items[0].name, price=12.5, period="2026-06-01 00:00:00")
        return make(items, unit), items

    def test_price_tags_receipt(self):
        doc, items = self._tag_doc(lambda items, unit: make_purchase_receipt(
            inventory=[_row(i, qty=2) for i in items], warehouse=unit.name))
        html = onec_form(doc, "price_tags")
        self.assertIn("Підпис _____________________", html)
        self.assertIn("12,50", html)  # the retail price of the first item
        self.assertIn(items[0].item_name, html)
        self.assertIn(items[5].item_name, html)
        parts = build(doc, "price_tags")[1]
        # 6 tags = a strip of 5 and a strip of 1 (1C: ТекСтолбец = 5)
        self.assertEqual([p[2] for p in parts], [5, 1])
        self.assertEqual(html.count("Підпис _____________________"), 6)

    def test_price_tags_page_break_after_three_strips(self):
        item = _no_vat_item()
        items = [_no_vat_item() for _ in range(16)]
        doc = make_purchase_receipt(inventory=[_row(i) for i in items + [item]])
        parts = build(doc, "price_tags")[1]
        self.assertEqual([p if p == "\f" else p[2] for p in parts], [5, 5, 5, "\f", 2])

    def test_price_tags_surplus_and_transfer(self):
        item = _no_vat_item()
        self.assertIn("Підпис", onec_form(self._surplus([item]), "price_tags"))
        self.assertIn(item.item_name, onec_form(self._transfer([item])[0], "price_tags"))

    def test_labels_print_one_per_unit_with_ean_barcode(self):
        item = _no_vat_item()
        make_item_barcode(item=item.name, uom=item.stock_uom, barcode="4006381333931", barcode_type="ean13")
        other = _no_vat_item()  # without a barcode — skipped, as in the 1C inner join
        doc = make_purchase_receipt(inventory=[_row(item, qty=2), _row(other)])
        html = onec_form(doc, "labels")
        self.assertEqual(html.count('class="bo-label"'), 2)
        self.assertIn("4006381333931", html)
        self.assertIn("<svg", html)
        self.assertIn(item.item_name, html)
        self.assertNotIn(other.item_name, html)

    def test_ean13_encoding(self):
        from beeone_app.onec_forms.stock_prints import ean_modules

        bars = ean_modules("4006381333931")
        self.assertEqual(len(bars), 95)
        self.assertTrue(bars.startswith("101") and bars.endswith("101") and bars[45:50] == "01010")
        self.assertEqual(len(ean_modules("96385074")), 67)

    # -------------------------------------------------- Supplier Order
    def _order(self):
        item = _no_vat_item()
        doc = make_supplier_order(inventory=[_order_row(item, qty=3, price=100)])
        return doc, item

    def test_supplier_order_by_supplier_data(self):
        doc, item = self._order()
        frappe.get_doc({"doctype": "Counterparty Item Price", "counterparty": doc.counterparty, "item": item.name,
            "price": 90, "period": "2026-06-01 00:00:00", "supplier_sku": "ART-T3066",
            "counterparty_price_type": frappe.db.get_value("Counterparty Price Type", {}, "name") or make_cpt()}
        ).insert(ignore_permissions=True)
        self._areas_exist(doc, "supplier_order_supplier_data")
        html = onec_form(doc, "supplier_order_supplier_data")
        self.assertIn("Замовлення постачальнику №", html)
        self.assertIn("постачальника", html)  # the column «Артикул постачальника»
        self.assertIn("ART-T3066", html)
        self.assertIn("Всього найменувань 1, на суму 300,00", html)
        self.assertIn("Триста гривень", html)

    def test_supplier_order_corrected(self):
        doc, _item = self._order()
        self._areas_exist(doc, "supplier_order_corrected")
        html = onec_form(doc, "supplier_order_corrected")
        self.assertIn("Замовлення постачальнику №", html)
        self.assertIn("Всього найменувань 1, на суму 300,00", html)
        self.assertIn("Триста гривень", html)

    def test_supplier_order_with_vat(self):
        rate = frappe.db.get_value("VAT Rate", {"rate": 20}, "name") or make_vat_rate(vat_kind="taxable", rate=20).name
        item = make_item(vat_rate=rate)
        doc = make_supplier_order(inventory=[_order_row(item, qty=3, price=100)])  # 300 + 60 ПДВ
        html = onec_form(doc, "supplier_order_corrected")
        self.assertIn("Сума ПДВ:", html)
        self.assertIn("60,00", html)
        self.assertIn("Всього із ПДВ:", html)
        self.assertIn("360,00", html)
        self.assertIn("Триста шістдесят гривень", html)
        self.assertIn("У т.ч. ПДВ: Шістдесят гривень", html)

    # -------------------------------------------------- Stock Surplus
    def _surplus(self, items, **values):
        organization = make_organization().name
        data = {"doctype": "Stock Surplus", "posting_date": "2026-06-15", "operation_kind": "surplus",
            "organization": organization, "warehouse": make_business_unit(unit_type="warehouse").name,
            "department": make_business_unit(unit_type="department").name,
            "income_item": make_income_expense_item(item_kind="income", expense_class=None, expense_element=None).name, "business_line": make_business_line().name,
            "inventory": [{"item": i.name, "qty": 2, "uom_doctype": "UOM", "uom": i.stock_uom, "conversion_factor": 1,
                "price": 50, "amount": 100} for i in items]}
        data.update(values)
        return frappe.get_doc(data).insert(ignore_permissions=True)

    def test_surplus_serial_list(self):
        enable_options("use_serial_numbers")
        item = _no_vat_item(use_serial_numbers=1)
        doc = self._surplus([item])
        doc.append("serial_numbers", {"inventory_row": 1, "serial_text": "SN-OPR-T3066"})
        html = onec_form(doc, "serial_list_stock")
        self.assertIn("SN-OPR-T3066", html)
        self.assertIn(item.item_name, html)

    def test_surplus_labels(self):
        item = _no_vat_item()
        make_item_barcode(item=item.name, uom=item.stock_uom, barcode="96385074", barcode_type="ean8")
        html = onec_form(self._surplus([item]), "labels")
        self.assertEqual(html.count('class="bo-label"'), 2)
        self.assertIn("96385074", html)

    # -------------------------------------------------- Stock Transfer
    def _transfer(self, items):
        organization = make_organization().name
        source = make_business_unit(unit_type="warehouse")
        target = make_business_unit(unit_type="warehouse")
        rows = [{"item": i.name, "qty": 4, "uom_doctype": "UOM", "uom": i.stock_uom, "conversion_factor": 1} for i in items]
        return make_stock_transfer(organization=organization, warehouse_from=source.name, warehouse_to=target.name,
            inventory=rows), (source, target)

    def test_transfer_ttn(self):
        item = _no_vat_item(weight=2.5)
        doc, (source, target) = self._transfer([item, item])
        self._areas_exist(doc, "stock_transfer_ttn")
        html = onec_form(doc, "stock_transfer_ttn")  # always the 2024 form, no settings
        self.assertIn("ТОВАРНО-ТРАНСПОРТНА НАКЛАДНА", html.upper())
        self.assertIn('"', html.split("року")[0][-40:])  # the date of the 2024 form is in quotes
        self.assertIn(item.item_name, html)
        parts = dict((p[0], p[1]) for p in build(doc, "stock_transfer_ttn")[1] if isinstance(p, tuple))
        self.assertTrue(parts["Шапка"]["НомерДокумента"].startswith("П"))
        self.assertEqual(parts["Шапка"]["ОтпущеноНаСуммуПрописью"].split()[0], "Нуль")
        self.assertEqual(parts["Шапка"]["КоличествоМестПрописью"], "вісім")  # 2 rows × 4 → grouped 8
        self.assertEqual(parts["Строка"]["Количество"], 8)  # the same item and unit are grouped
        self.assertEqual(parts["Всего"]["ИтогоКоличество"], 8)
        self.assertEqual(parts["Шапка"].get("ПунктПогрузки", ""), "")  # the dialog fields of 1C are not in the document

    def test_transfer_ttn_2024_form_any_date(self):
        from beeone_app.onec_forms import stock_prints

        self.assertFalse(hasattr(stock_prints, "TTN_2024_START"))
        item = _no_vat_item()
        doc, _units = self._transfer([item])
        for posting_date in ("2018-05-10", "2019-08-01", "2026-12-21"):
            with self.subTest(posting_date=posting_date):
                doc.posting_date = posting_date
                day, month, year = posting_date[8:], posting_date[5:7], posting_date[:4]
                html = onec_form(doc, "stock_transfer_ttn")
                self.assertIn("ТОВАРНО-ТРАНСПОРТНА НАКЛАДНА", html.upper())
                parts = dict((p[0], p[1]) for p in build(doc, "stock_transfer_ttn")[1] if isinstance(p, tuple))
                self.assertTrue(parts["Шапка"]["ДатаДокумента"].startswith(f'"{day}" '))  # quoted date of the 2024 form
                self.assertTrue(parts["Шапка"]["ДатаДокумента"].endswith(f"{year} року"))
                self.assertNotIn("ПлательщикПредставление", parts["Шапка"])

    def test_transfer_blank_sender_and_receiver(self):
        item = _no_vat_item()
        doc, (source, target) = self._transfer([item])
        for form, unit in (("stock_transfer_blank_sender", source), ("stock_transfer_blank_receiver", target)):
            with self.subTest(form=form):
                self._areas_exist(doc, form)
                html = onec_form(doc, form)
                self.assertIn("Найменування товару", html)
                self.assertIn("Вільний залишок", html)
                self.assertIn(unit.title, html)  # the warehouse of the sender / the receiver
                row = [p[1] for p in build(doc, form)[1] if p[0] == "Список"][0]
                self.assertEqual(row["ЗначениеДопПоля_0"], 4)

    def test_transfer_price_tags_and_labels(self):
        item = _no_vat_item()
        make_item_barcode(item=item.name, uom=item.stock_uom, barcode="4006381333931", barcode_type="ean13")
        doc, _units = self._transfer([item])
        self.assertIn(item.item_name, onec_form(doc, "price_tags"))
        self.assertEqual(onec_form(doc, "labels").count('class="bo-label"'), 4)  # qty 4 → 4 labels

    # -------------------------------------------------- Stock Count
    def _count(self):
        item = _no_vat_item(item_name="Товар інвентаризації")
        doc = make_stock_count()
        doc.inventory[0].item = item.name
        doc.inventory[0].uom = item.stock_uom
        row = doc.inventory[0]
        row.accounting_qty, row.actual_qty, row.unit_cost = 5, 3, 20
        return doc, item

    def test_stock_count_act(self):
        doc, item = self._count()
        self._areas_exist(doc, "stock_count")
        html = onec_form(doc, "stock_count")
        self.assertIn("Інвентаризація товарів на складі №", html)
        self.assertIn(item.item_name, html)
        parts = dict((p[0], p[1]) for p in build(doc, "stock_count")[1])
        self.assertEqual((parts["Строка"]["Количество"], parts["Строка"]["КоличествоПоУчету"]), (3, 5))
        self.assertEqual((parts["Строка"]["Сумма"], parts["Строка"]["СуммаПоУчету"]), (60, 100))
        self.assertEqual((parts["Итого"]["Всего"], parts["Итого"]["ВсегоПоУчету"]), ("60,00", "100,00"))
        self.assertIn("Всього найменувань 1, на суму 60,00 грн", html)
        self.assertIn("Шістдесят гривень", html)

    def test_stock_count_act_rounds_rows_before_totals(self):
        doc, _item = self._count()
        template_row = doc.inventory[0]
        doc.inventory = []
        for _ in range(3):
            row = doc.append("inventory", {"item": template_row.item, "uom_doctype": "UOM", "uom": template_row.uom,
                "conversion_factor": 1})
            row.accounting_qty, row.actual_qty, row.unit_cost = 0.333, 0.333, 10.05  # 3.34665 → 3,35 per row
        parts = build(doc, "stock_count")[1]
        self.assertEqual([p[1]["Сумма"] for p in parts if p[0] == "Строка"], [3.35, 3.35, 3.35])
        totals = dict((p[0], p[1]) for p in parts)["Итого"]
        self.assertEqual((totals["Всего"], totals["ВсегоПоУчету"]), ("10,05", "10,05"))
        self.assertIn("Всього найменувань 3, на суму 10,05 грн", onec_form(doc, "stock_count"))

    def test_stock_count_m21(self):
        doc, item = self._count()
        self._areas_exist(doc, "stock_count_m21")
        html = onec_form(doc, "stock_count_m21")
        self.assertIn("ІНВЕНТАРИЗАЦІЙНИЙ ОПИС", html.upper())
        self.assertIn(item.item_name, html)
        parts = dict((p[0], p[1]) for p in build(doc, "stock_count_m21")[1])
        self.assertEqual((parts["Строка"]["Количество"], parts["Строка"]["ЦенаРегл"]), (3, 20))
        self.assertEqual(parts["Подвал"]["КоличествоНаименований"], 1)
        self.assertEqual(parts["Подвал"]["КоличествоНаименованийПрописью"], "один")


def make_cpt():
    from beeone_app.tests.factories.pricing import make_counterparty_price_type

    return make_counterparty_price_type().name
