# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3067: print forms of the money documents as in 1C UTP 1.2.76.1 (docs/компанія/друковані-форми-1с.md).

Each form prints a demo document without an error, the HTML holds the texts of the 1C template with the sums of the
document, and every form is in the print menu under its 1C name. Sources: Documents/АвансовыйОтчет, ЗаявкаНаРасходование-
Средств, ПлатежноеПоручениеИсходящее (ObjectModule.bsl), CommonTemplates/ПлатежноеПоручение*, ПКО/РКО — T-2740.
"""

import datetime

import frappe

from beeone_app.company.printing import list_formats, main_format
from beeone_app.onec_forms import build, forms, onec_form, renderers
from beeone_app.onec_forms.common import template
from beeone_app.onec_forms import money as m
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import enable_options, make_bank_account, make_currency, make_business_unit, make_organization
from beeone_app.tests.factories.counterparties import make_counterparty, make_counterparty_contract
from beeone_app.tests.factories.finance import make_income_expense_item
from beeone_app.tests.factories.money import (
    make_bank_payment,
    make_cash_payment,
    make_cash_receipt,
    make_payment_order,
    post_advance_settlement,
)
from beeone_app.tests.factories.payroll import make_employee, make_payroll_statement
from beeone_app.tests.factories.pricing import make_item_price, make_price_type
from beeone_app.tests.factories.products import make_item, make_vat_rate

MENU = {
    "Expense Report": ["Авансовий звіт (1С)", "Список серійних номерів (Авансовий звіт) (1С)",
        "Надходження на роздрібні склади в цінах АТТ (Авансовий звіт) (1С)"],
    "Payment Request": ["Заявка на витрачання коштів (1С)"],
    "Payment Order": ["Платіжна інструкція за дорученням (1С)", "Платіжне доручення, стара версія (Платіжне доручення) (1С)",
        "Відомість перерахування зарплати (Платіжне доручення) (1С)"],
    "Bank Payment": ["Платіжна інструкція (1С)", "Платіжне доручення, стара версія (Списання з рахунку) (1С)",
        "Відомість перерахування зарплати (Списання з рахунку) (1С)"],
    "Cash Receipt": ["Прибутковий касовий ордер (1С)"],
    "Cash Payment": ["Видатковий касовий ордер (1С)"],
}
DISABLED = {"Expense Report": "expense_report_form", "Payment Request": "payment_request_form"}


def _no_vat_item(**values):
    no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or make_vat_rate(vat_kind="not_object", rate=0).name
    return make_item(vat_rate=no_vat, **values)


class TestT3067MoneyPrintForms1C(BeeOneTestCase):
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
                self.assertEqual(main_format(doctype), names[0])
        for doctype, name in DISABLED.items():  # replaced by the form of 1C
            self.assertEqual(frappe.db.get_value("Print Format", name, "disabled"), 1)
            self.assertNotIn(name, list_formats(doctype))
            self.assertEqual(frappe.get_meta(doctype).default_print_format, MENU[doctype][0])

    def test_print_formats_call_registered_forms(self):
        for names in MENU.values():
            for name in names:
                html = frappe.db.get_value("Print Format", name, "html")
                self.assertIn(html.split('"')[1], {**forms(), **renderers()}, name)

    def test_templates_are_the_1c_files(self):
        for form in ("expense_report", "payment_request", "payment_order_old", "payroll_transfer"):
            self.assertTrue(template(forms()[form][1]).areas, form)
        for name in ("avansovyi_zvit_bukh.xml", "avansovyi_zvit_2011.xml", "avansovyi_zvit_2014.xml",
                "avansovyi_zvit_2015.xml", "avansovyi_zvit_2016.xml", "avansovyi_zvit_2023.xml",
                "platizhne_doruchennia_valiuta.xml"):
            self.assertIn("Шапка" if "doruch" in name else "Заголовок", template(name).areas, name)

    # -------------------------------------------------- Expense Report
    def _report(self, posting_date="2026-03-15", advance_date="2026-03-10", **values):
        """Report of 900: goods 2 × 150 = 300 without VAT, an expense 500 + VAT 100 = 600; the advance of 1000."""
        enable_options("use_advance_holders")
        organization = make_organization().name
        holder = make_employee(organization=organization)
        item = _no_vat_item()
        expense = make_income_expense_item()
        supplier = make_counterparty(is_supplier=1)
        advance = make_cash_payment(organization=organization, operation_kind="advance_issue",
            advance_holder=holder.name, document_amount=1000, posting_date=advance_date)
        post_advance_settlement(organization, holder.name, advance.currency, advance.name, 1000, date=advance_date)
        data = {
            "doctype": "Expense Report", "number": "АЗ-000007", "posting_date": posting_date, "posting_time": "12:00:00",
            "organization": organization, "advance_holder": holder.name, "currency": advance.currency,
            "exchange_rate": 1, "exchange_multiplicity": 1, "amount_includes_vat": 0, "attachments_count": 3,
            "expense_purpose": "Службове відрядження до Львова", "advance_total": 900, "spent_total": 900,
            "balance_total": 0,
            "inventory": [{"item": item.name, "uom": item.stock_uom, "qty": 2, "price": 150, "amount": 300,
                "vat_amount": 0, "total": 300, "supplier": supplier.name, "supplier_document": "ТН-15"}],
            "expenses": [{"description": "Канцтовари", "income_expense_item": expense.name, "amount": 500,
                "vat_amount": 100, "total": 600, "supplier": supplier.name, "supplier_document": "РН-8"}],
            "advance_payments": [{"issue_document_type": "Cash Payment", "issue_document": advance.name,
                "balance_before": 1000, "covered_amount": 900}],
            **values,
        }
        doc = frappe.get_doc(data)
        doc.flags.ignore_validate = True
        doc.insert(ignore_permissions=True, ignore_mandatory=True)
        return doc, advance, item

    def _ledger(self, doc, dr, cr, amount, line=1):
        accounts = {a.code: a.name for a in frappe.get_all("Ledger Account", fields=["name", "code"],
            filters={"code": ["in", [dr, cr]]})}
        entry = frappe.get_doc({"doctype": "Ledger Entry", "registrar_type": doc.doctype, "registrar": doc.name,
            "line_no": line, "posting_date": doc.posting_date, "posting_time": "12:00:00",
            "organization": doc.organization, "account_dr": accounts[dr], "account_cr": accounts[cr], "amount": amount})
        entry.name = frappe.generate_hash(length=10)
        entry.db_insert()  # the register is written by posting only: the entry of the posting is put directly

    def test_expense_report_1c(self):
        doc, advance, item = self._report()
        self._ledger(doc, "281", "372", 300)
        self._ledger(doc, "631", "372", 600, line=2)
        self._areas_exist(doc, "expense_report")
        self.assertEqual(m.advance_report_variant(doc)[0], "avansovyi_zvit_2023.xml")
        html = onec_form(doc, "expense_report")
        for text in ("Звіт про використання коштів / електронних грошей, виданих на відрядження або під звіт",
                "№ АЗ-000007 від 15.03.2026 року", "Залишок попереднього авансу", "Дебет рахунка", "Усього отримано",
                "Контр.", "на підставі док.", "Іваненко Петро Олексійович", "Службове відрядження до Львова"):
            self.assertIn(text, html)
        parts = dict((p[0], p[1]) for p in build(doc, "expense_report")[1] if p[0] in ("Заголовок", "Итого"))
        head = parts["Заголовок"]
        # the balance on the date of the report 1000 less the advances received 1000 = 0 at the start; 0 + 1000 − 900 = 100
        self.assertEqual((head["НачальныйОстаток"], head["ИтогВсегоПолучено"], head["Израсходовано"], head["КонечныйОстаток"]),
            (0, 1000, 900, 100))
        self.assertEqual(head["Получено1"], 1000)
        self.assertTrue(head["Документ1"].startswith("Видатковий касовий ордер №"))
        self.assertEqual(head["СуммаОтчетПодтверждаю"], "Дев'ятсот гривень 00 копійок")
        self.assertEqual((head["СчетДт1"], head["СчетКт1"], head["Сумма1"]), ("281", "372", 300))
        self.assertEqual((head["СчетДт2"], head["СчетКт2"], head["Сумма2"]), ("631", "372", 600))
        self.assertEqual(head["КоличествоДокументов"], 3)
        self.assertEqual(parts["Итого"]["СуммаСНДС"], 900)
        rows = [p for p in build(doc, "expense_report")[1] if p[0] in ("Строка", "СтрокаСНДС")]
        # ordered by the document number as 1С (РН-8 before ТН-15): the expense with VAT, then the goods without VAT
        self.assertEqual([r[0] for r in rows], ["СтрокаСНДС", "Строка"])
        self.assertEqual((rows[0][1]["СуммаБезНДС"], rows[0][1]["СуммаНДС"], rows[1][1]["СуммаБезНДС"]), (500, 100, 300))
        self.assertEqual(rows[0][1]["СчетНДС"], "644")
        self.assertIn("Контр.", html)

    def test_expense_report_overspend_and_template_by_date(self):
        doc, _advance, _item = self._report(spent_total=1250)
        self._ledger(doc, "281", "372", 300)
        self._ledger(doc, "631", "372", 950.5, line=2)
        head = dict(build(doc, "expense_report")[1])["Заголовок"]
        # 1000 − 1000 + 1000 − 1250 = −250: the overspend is returned in hryvnias
        self.assertEqual((head["КонечныйПерерасход"], head["ВалютаОстатокПерерасход"]), (250, "грн,коп."))
        self.assertNotIn("КонечныйОстаток", head)
        for date, name in (("2010-12-01", "avansovyi_zvit_bukh.xml"), ("2012-06-01", "avansovyi_zvit_2011.xml"),
                ("2014-06-01", "avansovyi_zvit_2014.xml"), ("2016-01-01", "avansovyi_zvit_2015.xml"),
                ("2023-07-12", "avansovyi_zvit_2016.xml"), ("2023-07-13", "avansovyi_zvit_2023.xml")):
            doc.posting_date = date
            self.assertEqual(m.advance_report_variant(doc)[0], name)
            self.assertIn("Звіт про використання коштів", onec_form(doc, "expense_report"))
        # templates up to 2016 hold the sums in whole units and kopecks, the later — in one cell
        doc.posting_date = "2014-06-01"
        head = dict(build(doc, "expense_report")[1])["Заголовок"]
        self.assertEqual((head["СуммаБезКопеек2"], head["СуммаКопейки2"]), ("950", "50"))
        doc.posting_date = "2010-12-01"  # the form before 31.01.2011: the lists of Дт and of Кт
        head = dict(build(doc, "expense_report")[1])["Заголовок"]
        self.assertEqual((head["СчетДт1"], head["СуммаБезКопеекДт1"], head["СчетКт1"], head["СуммаБезКопеекКт1"],
            head["СуммаКопейкиКт1"]), ("281", "300", "372", "1250", "50"))

    def test_expense_report_kopecks_of_old_templates(self):
        self.assertEqual(m._kopecks(1234.5), ("1234", "50"))
        self.assertEqual(m._kopecks(300), ("300", "00"))
        self.assertEqual(m._kopecks(0.05), ("0", "05"))
        self.assertEqual(m._kopecks(0), ("", ""))

    def test_expense_report_serial_list_and_att(self):
        doc, _advance, item = self._report()
        self._areas_exist(doc, "expense_report_serial_list")
        html = onec_form(doc, "expense_report_serial_list")
        self.assertIn("Список серійних номерів", html)
        self.assertIn("Номенклатура / серійний номер", html)
        # ATT: the warehouse is a retail store with the price 200 → 2 × 200 = 400
        price_type = make_price_type()
        unit = make_business_unit(unit_type="retail_store", retail_price_type=price_type.name)
        make_item_price(price_type=price_type.name, item=item.name, price=200, period="2026-01-01 00:00:00")
        doc.warehouse = unit.name
        self._areas_exist(doc, "expense_report_att_income")
        html = onec_form(doc, "expense_report_att_income")
        self.assertIn("Сума продажна", html)
        self.assertIn("Всього прийнято 1 найменувань, на суму 400,00", html)
        self.assertIn("Чотириста гривень", html)

    # -------------------------------------------------- Payment Request
    def test_payment_request_1c(self):
        from beeone_app.tests.factories.money import make_cash_flow_item

        organization = make_organization().name
        account = make_bank_account(owner=organization).name
        supplier = make_counterparty(is_supplier=1)
        contract = make_counterparty_contract(counterparty=supplier.name, organization=organization,
            contract_kind="with_supplier")
        doc = frappe.get_doc({"doctype": "Payment Request", "number": "ЗВ-000012", "posting_date": "2026-03-15",
            "organization": organization, "requester": make_employee(organization=organization).name,
            "counterparty": supplier.name, "contract": contract.name, "cash_kind": "bank", "bank_account": account,
            "currency": "UAH", "exchange_rate": 1, "exchange_multiplicity": 1,
            "cash_flow_item": make_cash_flow_item(direction="payment").name, "document_amount": 2500,
            "payment_date": "2026-03-20", "payment_purpose": "Оплата за послуги"})
        doc.insert(ignore_permissions=True, ignore_mandatory=True)
        self._areas_exist(doc, "payment_request")
        html = onec_form(doc, "payment_request")
        for text in ("Заявка на витрачання коштів № ЗВ-000012 від 15 березня 2026 р.", "Оплата постачальнику", "Безготівкова",
                "Не розміщено", "Оплата за послуги", "Іваненко Петро Олексійович", supplier.counterparty_name):
            self.assertIn(text, html)
        parts = dict(build(doc, "payment_request")[1])
        self.assertEqual((parts["СтрокаРасчеты"]["СуммаПлатежа"], parts["СтрокаРасчеты"]["СуммаВзаиморасчетов"],
            parts["СтрокаРасчеты"]["ТекущийДолг"]), (2500, 2500, 2500))
        self.assertEqual(parts["Заголовок"]["СуммаДокумента"], 2500)
        doc.counterparty = None
        with self.assertRaises(frappe.ValidationError):
            onec_form(doc, "payment_request")

    # -------------------------------------------------- Payment Order / Bank Payment
    def test_payment_order_old_version(self):
        doc = make_payment_order(document_amount=1234.5, payment_purpose="Оплата за товар, без ПДВ")
        self._areas_exist(doc, "payment_order_old")
        html = onec_form(doc, "payment_order_old")
        for text in ("Одна тисяча двісті тридцять чотири гривні 50 копійок", "Оплата за товар, без ПДВ", "1234,50"):
            self.assertIn(text, html)
        for _area, params in build(doc, "payment_order_old")[1]:
            self.assertEqual(params["КодБанкаПлательщика"], "300001")  # МФО of the bank of the factories
            self.assertEqual(params["КодБанкаПолучателя"], "300001")
        # the same form prints Bank Payment of the order
        payment = make_bank_payment()
        self.assertTrue(onec_form(payment, "payment_order_old"))

    def test_payment_order_in_currency(self):
        enable_options("use_multi_currency")
        organization = make_organization().name
        account = make_bank_account(owner=organization, currency=make_currency("USD").name).name
        counterparty = make_counterparty()
        doc = make_payment_order(organization=organization, bank_account=account, document_amount=250,
            payment_purpose="Payment for goods", counterparty=counterparty.name,
            counterparty_bank_account=make_bank_account(owner=counterparty.name, owner_type="counterparty",
                currency="USD").name)
        for form in ("payment_order", "payment_order_old"):
            html = onec_form(doc, form)
            self.assertIn("Payment for goods", html)
            self.assertIn("Двісті п'ятдесят", html)
        self.assertEqual(frappe.db.get_value("Bank Account", doc.bank_account, "currency"), "USD")
        with self.assertRaises(frappe.ValidationError):  # 1С: the form for hryvnias refuses a foreign currency
            m.payment_order_old_parts(doc)
        self.assertEqual(m.payment_order_currency_parts(doc)[0][1]["КодВалюты"],
            frappe.db.get_value("Currency", "USD", "numeric_code"))

    def test_payroll_transfer_list(self):
        organization = make_organization().name
        bank = make_counterparty()
        employees = [make_employee(organization=organization, payout_method="card",
            iban="UA213223130000026007233566001") for _ in range(2)]
        sheet = make_payroll_statement(organization=organization, payout_method="card", cash_account_type="Bank Account",
            cash_account=make_bank_account(owner=organization).name)
        for employee, amount in zip(employees, (7000.5, 3000)):
            sheet.append("employees", {"employee": employee.name, "amount": amount, "iban": "UA213223130000026007233566001",
                "paid": 1})
        sheet.save(ignore_permissions=True)
        for row in sheet.employees:  # «paid» is set by the payment of the statement
            frappe.db.set_value("Payroll Statement Employee", row.name, "paid", 1)
        # the order is only printed: the kind and the statement are set on the object (the approval of the statement
        # that the document asks for is not the subject of the form)
        doc = make_payment_order(organization=organization, counterparty=bank.name, document_amount=10000.5)
        doc.operation_kind, doc.payroll_sheet = "payroll", sheet.name
        self._areas_exist(doc, "payroll_transfer")
        html = onec_form(doc, "payroll_transfer")
        self.assertIn("Згідно розрахункової відомості", html)
        self.assertIn("10000.5 грн.", html)
        self.assertIn("3000.00", html)
        self.assertIn("7000.50", html)
        self.assertIn("Іваненко Петро Олексійович", html)
        rows = [p[1] for p in build(doc, "payroll_transfer")[1] if p[0] == "ВыплатаЗаработнойПлаты"]
        self.assertEqual([r["Сумма"] for r in rows], ["3000.00", "7000.50"])  # by the amount ascending
        # other kind of operation — no list
        other = make_payment_order()
        with self.assertRaises(frappe.ValidationError):
            onec_form(other, "payroll_transfer")

    # -------------------------------------------------- the existing forms keep working
    def test_existing_1c_forms_still_print(self):
        receipt = make_cash_receipt()
        self.assertIn("Прибутковий касовий ордер", onec_form(receipt, "cash_receipt"))
        payment = make_cash_payment()
        self.assertIn("Видатковий касовий ордер", onec_form(payment, "cash_payment"))
        order = make_payment_order(document_amount=100)
        self.assertTrue(onec_form(order, "payment_order"))
