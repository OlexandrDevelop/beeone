# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3065: print forms of the sales documents as in 1C UTP 1.2.76.1 (docs/компанія/друковані-форми-1с.md).

Forms: «Замовлення покупця / Рахунок на оплату (з урахуванням коригувань)» (ЗаказПокупателя, макет «СчетЗаказ»),
«Список серійних номерів» (Видаткова накладна, Повернення від покупця; загальний макет «СписокСерийныхНомеров»),
«Видаток з / Надходження на роздрібні склади в цінах АТТ» (загальний макет «ПриходРасходВЦенахАТТ»), «Акт звірки»
(АктСверкиВзаиморасчетов, макет «АктСверки»). Each form prints a demo document without an error and the HTML holds the
texts of the 1C template with the sums of the document.
"""

import frappe

from beeone_app.company.printing import list_formats, main_format
from beeone_app.onec_forms import build, onec_form
from beeone_app.onec_forms.common import template
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import enable_options, make_business_unit, make_currency, make_organization
from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
from beeone_app.tests.factories.pricing import make_item_price, make_price_type
from beeone_app.tests.factories.products import make_item, make_serial_number, make_vat_rate
from beeone_app.tests.factories.sales import (
    _order_line,
    make_customer_order,
    make_customer_return,
    make_sales_shipment,
)


def _no_vat_item(**values):
    no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or make_vat_rate(vat_kind="not_object", rate=0).name
    return make_item(vat_rate=no_vat, **values)


class TestT3065PrintForms1C(BeeOneTestCase):
    def _areas_exist(self, doc, form):
        name, parts, _page = build(doc, form)
        tpl = template(name)
        for part in parts:
            self.assertIn(part[0], tpl.areas, f"{form}: {part[0]}")

    # -------------------------------------------------- Customer Order (з урахуванням коригувань)
    def _order(self):
        item = _no_vat_item()
        return make_customer_order(inventory=[_order_line(item, 3, 100)]), item

    def test_customer_order_corrected(self):
        doc, item = self._order()
        self._areas_exist(doc, "customer_order_corrected")
        html = onec_form(doc, "customer_order_corrected")
        self.assertIn("Замовлення покупця №", html)
        self.assertIn("Всього найменувань 1", html)
        self.assertIn("300,00", html)  # 3 × 100
        self.assertNotIn("Вага замовлення", html)  # доопрацювання ТТВ — лише у «Замовлення покупця (1С)»

    def test_customer_order_invoice_corrected(self):
        doc, item = self._order()
        self._areas_exist(doc, "customer_order_invoice_corrected")
        html = onec_form(doc, "customer_order_invoice_corrected")
        self.assertIn("Рахунок на оплату по замовленню №", html)
        self.assertIn("Всього найменувань 1, на суму 300,00", html)
        self.assertIn("Триста гривень", html)

    # -------------------------------------------------- Список серійних номерів
    def _serials(self, make, table_row_extra):
        enable_options("use_serial_numbers")
        item = _no_vat_item(use_serial_numbers=1)
        numbers = [make_serial_number(item=item.name, serial_number=f"SN-T3065-{i}") for i in (1, 2)]
        rows = [{"item": item.name, "qty": 2, "uom_doctype": "UOM", "uom": item.stock_uom, "conversion_factor": 1,
            "price": 100, "amount": 200, "vat_rate": item.vat_rate, "vat_amount": 0, "total": 200, **table_row_extra}]
        doc = make(rows=rows)
        # the serial numbers are attached in memory: saving them needs the stock of the numbers (posting checks)
        for n in numbers:
            doc.append("serial_numbers", {"inventory_row": 1, "serial_number": n.name})
        return doc, item

    def _check_serials(self, doc, item):
        self._areas_exist(doc, "serial_list")
        html = onec_form(doc, "serial_list")
        self.assertIn("Список серійних номерів", html)
        self.assertIn("Номенклатура / серійний номер", html)
        self.assertIn(item.item_name, html)
        self.assertIn("SN-T3065-1", html)
        self.assertIn("SN-T3065-2", html)
        # одна номенклатура — один рядок «ТабНоменклатура», два рядки серійних номерів
        parts = build(doc, "serial_list")[1]
        self.assertEqual([p[0] for p in parts],
            ["Заголовок", "ТабШапка", "ТабНоменклатура", "ТабСерийныйНомер", "ТабСерийныйНомер", "ТабПодвал"])
        self.assertEqual(parts[2][1]["Количество"], 2)

    def test_serial_list_sales_shipment(self):
        self._check_serials(*self._serials(make_sales_shipment, {"stock_owner": "own"}))

    def test_serial_list_customer_return(self):
        self._check_serials(*self._serials(make_customer_return, {}))

    # -------------------------------------------------- «… в цінах АТТ»
    def _retail(self, make):
        price_type = make_price_type()
        unit = make_business_unit(unit_type="retail_store", retail_price_type=price_type.name)
        item = _no_vat_item()
        make_item_price(price_type=price_type.name, item=item.name, price=150, period="2026-06-01 00:00:00")
        rows = [{"item": item.name, "qty": 2, "uom_doctype": "UOM", "uom": item.stock_uom, "conversion_factor": 1,
            "price": 100, "amount": 200, "vat_rate": item.vat_rate, "vat_amount": 0, "total": 200}]
        return make(rows=rows, warehouse=unit.name), item

    def test_att_expense_sales_shipment(self):
        doc, item = self._retail(lambda **v: make_sales_shipment(**v))
        self._areas_exist(doc, "att_expense")
        html = onec_form(doc, "att_expense")
        self.assertIn("Сума продажна", html)
        self.assertIn("Всього відпущено 1 найменувань, на суму 300,00", html)  # 2 × 150
        self.assertIn("Відпустив", html)
        self.assertIn("Триста гривень", html)

    def test_att_income_customer_return(self):
        doc, item = self._retail(lambda **v: make_customer_return(**v))
        self._areas_exist(doc, "att_income")
        html = onec_form(doc, "att_income")
        self.assertIn("Всього прийнято 1 найменувань, на суму 300,00", html)
        self.assertIn("Прийняв", html)

    def test_att_without_retail_warehouse_gives_the_1c_message(self):
        doc = make_sales_shipment()  # звичайний склад — рухів по роздрібному складу немає
        self.assertIn("видаток з жодного роздрібного складу", onec_form(doc, "att_expense"))
        self.assertIn("надходження на жоден роздрібний склад", onec_form(make_customer_return(), "att_income"))

    # -------------------------------------------------- Акт звірки
    def _act(self, their_credit):
        organization = make_organization().name
        party = make_counterparty().name
        currency = make_currency("UAH").name
        contract = make_counterparty_contract(counterparty=party, organization=organization,
            contract_kind="with_customer", settlement_currency=currency).name
        link = {"document_type": "Counterparty Contract", "document": contract}
        return frappe.get_doc({
            "doctype": "Reconciliation Act", "posting_date": "2026-06-30", "organization": organization,
            "counterparty": party, "contract": contract, "currency": currency, "period_from": "2026-06-01",
            "period_to": "2026-06-30", "state": "agreed",
            "our_records": [
                {"operation_date": "2026-06-15", "description": "Видаткова накладна № 5", "our_debit": 1000, **link},
                {"operation_date": "2026-06-20", "description": "Оплата № 7", "our_credit": 400, **link}],
            "their_records": [
                {"operation_date": "2026-06-15", "description": "Прибуткова № 5", "their_credit": their_credit},
                {"operation_date": "2026-06-20", "description": "Платіж № 7", "their_debit": 400}],
        }).insert(ignore_permissions=True)

    def test_reconciliation_act_agreed(self):
        doc = self._act(1000)
        self._areas_exist(doc, "reconciliation_act")
        html = onec_form(doc, "reconciliation_act")
        self.assertIn("АКТ ЗВІРКИ", html)
        self.assertIn("взаємних розрахунків по стану за період: Червень 2026 р.", html)
        self.assertIn("Ми, що нижче підписалися", html)
        self.assertIn("________________", html)  # посада підписанта, якого немає, — підкреслення 1С
        self.assertNotIn("blank_tovarnoho", html)
        self.assertIn("Видаткова накладна № 5", html)
        self.assertIn("Платіж № 7", html)
        self.assertIn("на 30.06.2026 заборгованість на користь", html)
        self.assertIn("600,00 грн.", html)  # 1000 − 400 за даними організації
        self.assertNotIn("виявлена розбіжність", html)
        parts = dict((p[0], p[1]) for p in build(doc, "reconciliation_act")[1])
        self.assertEqual((parts["ОборотыИтог"]["СуммаОборотДт"], parts["ОборотыИтог"]["СуммаОборотКт"]), (1000, 400))
        self.assertEqual(parts["КонОстатки"]["СуммаКонечныйОстатокДт"], 600)
        self.assertEqual(parts["КонОстатки"]["СуммаКонечныйОстатокКтКонтр"], 600)

    def test_reconciliation_act_difference(self):
        doc = self._act(900)  # контрагент бачить 400 − 900 = −500, організація +600 → розбіжність 100
        html = onec_form(doc, "reconciliation_act")
        self.assertIn("В результаті звірки виявлена розбіжність інформації про стан розрахунків у розмірі 100,00 грн.", html)

    # -------------------------------------------------- Бланк товарного наповнення
    def _blank(self, doc, item):
        html = onec_form(doc, "blank")
        self.assertIn("Найменування товару", html)
        self.assertIn("Місце зберігання", html)
        self.assertIn("Вільний залишок", html)
        self.assertIn("Загальна вага товарів:", html)
        self.assertIn(item.item_name, html)
        parts = build(doc, "blank")[1]
        self.assertEqual([p[0] for p in parts if p[0] == "Список"], ["Список"])
        row = [p[1] for p in parts if p[0] == "Список"][0]
        self.assertEqual((row["НомерСтроки"], row["ЗначениеДопПоля_0"]), (1, 3))
        return html

    def test_blank_sales_shipment(self):
        item = _no_vat_item()
        rows = [{"item": item.name, "stock_owner": "own", "qty": 3, "uom_doctype": "UOM", "uom": item.stock_uom,
            "conversion_factor": 1, "price": 100, "amount": 300, "vat_rate": item.vat_rate, "vat_amount": 0, "total": 300}]
        doc = make_sales_shipment(rows=rows)
        html = self._blank(doc, item)
        self.assertIn("Видаткова накладна", html)

    def test_blank_customer_return(self):
        item = _no_vat_item()
        rows = [{"item": item.name, "qty": 3, "uom_doctype": "UOM", "uom": item.stock_uom, "conversion_factor": 1,
            "price": 100, "amount": 300, "vat_rate": item.vat_rate, "vat_amount": 0, "total": 300}]
        self._blank(make_customer_return(rows=rows), item)

    def test_blank_customer_order(self):
        item = _no_vat_item()
        self._blank(make_customer_order(inventory=[_order_line(item, 3, 100)]), item)

    # -------------------------------------------------- реєстрація форм
    def test_print_menu(self):
        expected = {
            "Customer Order": {"Замовлення покупця (з урахуванням коригувань) (1С)",
                "Бланк товарного наповнення (Замовлення покупця) (1С)",
                "Рахунок на оплату (з урахуванням коригувань) (1С)"},
            "Sales Shipment": {"Бланк товарного наповнення (Видаткова накладна) (1С)", "Список серійних номерів (Видаткова накладна) (1С)",
                "Видаток з роздрібних складів в цінах АТТ (Видаткова накладна) (1С)"},
            "Customer Return": {"Бланк товарного наповнення (Повернення від покупця) (1С)", "Список серійних номерів (Повернення від покупця) (1С)",
                "Надходження на роздрібні склади в цінах АТТ (Повернення від покупця) (1С)"},
            "Reconciliation Act": {"Акт звірки (1С)"},
        }
        for doctype, names in expected.items():
            with self.subTest(doctype=doctype):
                self.assertTrue(names <= set(list_formats(doctype)))
        self.assertEqual(main_format("Customer Return"), "Повернення від покупця (1С)")
        self.assertEqual(main_format("Customer Order"), "Замовлення покупця (1С)")
        self.assertEqual(main_format("Reconciliation Act"), "Акт звірки (1С)")
        self.assertEqual(frappe.db.get_value("Print Format", "reconciliation_act_form", "disabled"), 1)
        self.assertEqual(frappe.db.get_value("Print Format", "serial_list", "disabled"), 1)
