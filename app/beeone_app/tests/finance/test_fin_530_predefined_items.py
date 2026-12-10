# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

import importlib
from pathlib import Path

import frappe
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.finance import make_management_account

INCOME_IDS = {
    "sales_revenue", "other_income", "charity_aid", "payable_write_off_income",
    "surplus_income", "exchange_gain", "commission_income",
    "asset_revaluation_income", "other_operating_income",
}
EXPENSE_IDS = {
    "cost_of_goods", "cost_of_assets_sold", "asset_write_off", "depreciation",
    "bank_services", "loan_interest", "bad_debt", "shortage", "acquirer_commission",
    "commission_expense", "materials", "payroll", "social_contributions",
    "other_expenses", "exchange_loss",
    "rent", "workwear", "toll_processing", "warranty_obligations",
    "delivery_transport", "transfer_commission",  # T-2788
}
TITLES = {
    "sales_revenue": "Виручка від реалізації",
    "other_income": "Інші доходи",
    "charity_aid": "Благодійна допомога",
    "payable_write_off_income": "Списана кредиторська заборгованість",
    "surplus_income": "Лишки при інвентаризації",
    "exchange_gain": "Курсові різниці (дохід)",
    "commission_income": "Комісійна винагорода (дохід)",
    "cost_of_goods": "Собівартість реалізації",
    "cost_of_assets_sold": "Собівартість реалізованих необоротних активів",
    "asset_write_off": "Списання необоротних активів",
    "depreciation": "Амортизація",
    "bank_services": "Банківські послуги",
    "loan_interest": "Відсотки за кредитом",
    "bad_debt": "Безнадійна дебіторська заборгованість",
    "shortage": "Нестачі і втрати",
    "acquirer_commission": "Комісія еквайра",
    "commission_expense": "Комісійна винагорода (витрата)",
    "materials": "Матеріали",
    "payroll": "Оплата праці",
    "social_contributions": "Відрахування на соціальні заходи",
    "other_expenses": "Інші витрати",
    "exchange_loss": "Курсові різниці (витрата)",
    "rent": "Оренда",
    "workwear": "Спецодяг і МШП",
    "toll_processing": "Давальницька переробка",
    "warranty_obligations": "Гарантійні зобов'язання",
    "delivery_transport": "Транспортні послуги (доставка покупцям)",
    "transfer_commission": "Комісія за грошовий переказ",
    "asset_revaluation_income": "Дооцінка необоротних активів",
    "other_operating_income": "Інші операційні доходи",
}
ELEMENTS = [
    "Матеріальні затрати",
    "Оплата праці",
    "Відрахування на соціальні заходи",
    "Амортизація",
    "Інші операційні витрати",
]


class TestFin530PredefinedItems(BeeOneTestCase):
    """Contract tests for FIN-530: 22 predefined Income Expense Items."""

    def setUp(self):
        super().setUp()
        self._cleanup()
        for code, title in (("60", "Доходи"), ("70", "Витрати")):
            if not frappe.db.exists("Management Account", {"code": code}):
                make_management_account(code=code, title=title, account_type="active")

    def tearDown(self):
        self._cleanup()
        super().tearDown()

    def _cleanup(self):
        frappe.db.sql(
            """DELETE FROM `tabIncome Expense Item`
               WHERE predefined_id IS NOT NULL AND predefined_id != ''
                  OR title IN ('Сировина')"""
        )

    def _execute_patch(self):
        module = importlib.import_module("beeone_app.finance.patches.create_predefined_items")
        module.execute()

    def _item(self, predefined_id):
        return frappe.db.get_value(
            "Income Expense Item",
            {"predefined_id": predefined_id},
            ["name", "title", "item_kind", "expense_class", "distribution_method",
             "management_account", "expense_element", "is_group", "parent_item"],
            as_dict=True,
        )

    def _account_code(self, item):
        return frappe.db.get_value("Management Account", item.management_account, "code")

    def test_22_predefined_created(self):
        self._execute_patch()
        rows = frappe.get_all(
            "Income Expense Item",
            filters={"predefined_id": ["is", "set"]},
            fields=["predefined_id", "item_kind", "is_group", "parent_item"],
        )
        self.assertEqual(len(rows), 30)
        self.assertEqual({r.predefined_id for r in rows}, INCOME_IDS | EXPENSE_IDS)
        self.assertEqual(sum(1 for r in rows if r.item_kind == "income"), 9)
        self.assertEqual(sum(1 for r in rows if r.item_kind == "expense"), 21)
        # flat list: no groups, no parents
        self.assertFalse(any(r.is_group or r.parent_item for r in rows))

    def test_titles_and_accounts(self):
        self._execute_patch()
        for pid, title in TITLES.items():
            item = self._item(pid)
            self.assertIsNotNone(item, pid)
            self.assertEqual(item.title, title, pid)
            expected = "60" if pid in INCOME_IDS else "70"
            self.assertEqual(self._account_code(item), expected, pid)

    def test_predefined_constant(self):
        module = importlib.import_module("beeone_app.finance.data.income_expense_items")
        self.assertEqual(len(module.PREDEFINED), 30)
        self.assertEqual({row[0] for row in module.PREDEFINED}, INCOME_IDS | EXPENSE_IDS)
        self.assertEqual({row[0]: row[1] for row in module.PREDEFINED}, TITLES)

    def test_sales_revenue(self):
        self._execute_patch()
        item = self._item("sales_revenue")
        self.assertEqual(item.title, "Виручка від реалізації")
        self.assertEqual(item.item_kind, "income")
        self.assertEqual(self._account_code(item), "60")

    def test_cost_of_goods_service(self):
        self._execute_patch()
        item = self._item("cost_of_goods")
        self.assertEqual(item.item_kind, "expense")
        self.assertEqual(item.expense_class, "cost_of_goods")
        self.assertEqual(self._account_code(item), "70")
        self.assertFalse(item.distribution_method)
        self.assertFalse(item.expense_element)

    def test_exchange_items(self):
        self._execute_patch()
        gain = self._item("exchange_gain")
        self.assertEqual(gain.item_kind, "income")
        loss = self._item("exchange_loss")
        self.assertEqual(loss.item_kind, "expense")
        self.assertEqual(loss.expense_class, "exchange_difference")
        self.assertFalse(loss.expense_element)

    def test_depreciation_indirect_with_element(self):
        self._execute_patch()
        item = self._item("depreciation")
        self.assertEqual(item.expense_class, "indirect")
        self.assertEqual(item.distribution_method, "by_revenue")
        self.assertEqual(item.expense_element, "Амортизація")

    def test_payroll_and_social_direct(self):
        self._execute_patch()
        payroll = self._item("payroll")
        social = self._item("social_contributions")
        self.assertEqual(payroll.expense_class, "direct")
        self.assertEqual(payroll.expense_element, "Оплата праці")
        self.assertEqual(social.expense_class, "direct")
        self.assertEqual(social.expense_element, "Відрахування на соціальні заходи")

    def test_materials_direct_element(self):
        self._execute_patch()
        item = self._item("materials")
        self.assertEqual(item.expense_class, "direct")
        self.assertEqual(item.expense_element, "Матеріальні затрати")

    def test_charity_aid_income(self):
        self._execute_patch()
        item = self._item("charity_aid")
        self.assertEqual(item.title, "Благодійна допомога")
        self.assertEqual(item.item_kind, "income")

    def test_other_expenses_indirect(self):
        self._execute_patch()
        item = self._item("other_expenses")
        self.assertEqual(item.expense_class, "indirect")
        self.assertEqual(item.distribution_method, "by_revenue")

    def test_indirect_items_by_revenue_default_element(self):
        self._execute_patch()
        for pid in ("bank_services", "acquirer_commission", "commission_expense", "other_expenses"):
            item = self._item(pid)
            self.assertEqual(item.expense_class, "indirect", pid)
            self.assertEqual(item.distribution_method, "by_revenue", pid)
            self.assertEqual(item.expense_element, "Інші операційні витрати", pid)

    def test_other_class_items(self):
        self._execute_patch()
        for pid in ("loan_interest", "bad_debt", "shortage", "asset_write_off", "cost_of_assets_sold"):
            item = self._item(pid)
            self.assertEqual(item.expense_class, "other", pid)
            self.assertFalse(item.expense_element, pid)

    def test_incomes_have_no_expense_fields(self):
        self._execute_patch()
        for pid in INCOME_IDS:
            item = self._item(pid)
            self.assertFalse(item.expense_class, pid)
            self.assertFalse(item.expense_element, pid)

    def test_patch_idempotent(self):
        self._execute_patch()
        self._execute_patch()
        count = frappe.db.count("Income Expense Item", {"predefined_id": ["is", "set"]})
        self.assertEqual(count, 30)

    def test_renamed_survives_patch(self):
        self._execute_patch()
        name = self._item("materials").name
        frappe.db.set_value("Income Expense Item", name, "title", "Сировина")
        self._execute_patch()
        self.assertEqual(frappe.db.count("Income Expense Item", {"predefined_id": "materials"}), 1)
        self.assertEqual(frappe.db.get_value("Income Expense Item", name, "title"), "Сировина")
        self.assertEqual(frappe.db.count("Income Expense Item", {"title": "Матеріали", "predefined_id": ["is", "set"]}), 0)

    def test_expense_elements_constant(self):
        module = importlib.import_module("beeone_app.finance.data.income_expense_items")
        self.assertEqual(list(module.EXPENSE_ELEMENTS), ELEMENTS)

    def test_patches_txt_registration(self):
        path = Path(__file__).resolve().parents[2] / "patches.txt"
        self.assertIn(
            "beeone_app.finance.patches.create_predefined_items",
            path.read_text(encoding="utf-8").splitlines(),
        )

    def test_role_actions_on_predefined(self):
        self._execute_patch()
        name = self._item("other_expenses").name
        with self.as_user(["Бухгалтер-обліковець"]):
            doc = frappe.get_doc("Income Expense Item", name)
            doc.comment = "Перевірено бухгалтером"
            doc.save()
            self.assertEqual(doc.comment, "Перевірено бухгалтером")
        with self.as_user(["Керівник"]):
            doc = frappe.get_doc("Income Expense Item", name)
            doc.comment = "Перевірено керівником"
            doc.save()
        with self.as_user(["Менеджер з продажу"]):
            doc = frappe.get_doc("Income Expense Item", name)
            self.assertTrue(frappe.has_permission("Income Expense Item", "read", doc=doc))
            doc.comment = "Спроба менеджера"
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                doc.save()
